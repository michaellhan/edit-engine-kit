// vision_text: on-screen text (OCR) of a video's frames from Apple Vision (VNRecognizeTextRequest), for measuring
// caption typography in reference edits (src/edit_engine/captionstudy.py).
//
//   vision_text VIDEO [--fps 15] [--start S] [--end E | --duration D] [--min-height 0.008] [--level accurate|fast]
//               [--squash 0.5,0.25] [--no-faces]
//
// Frames are decoded sequentially with AVAssetReader (no seeking) and sampled at t_k = start + k/fps: each sample
// takes the decoded frame nearest t_k among frames at or after `start` (the same picking as vision_matte). A source
// frame picked twice (--fps above the source rate) is recognised and printed once. The track's preferred
// transform is applied, so boxes are in the upright frame.
//
// Memory: every decoded frame is an IOSurface owned by VTDecoderXPCService (it does not show in this process's
// footprint). Each loop step and each sample's recognition run inside `autoreleasepool`, sample buffers are
// dropped as soon as they are passed, and the squash passes render through one shared CIContext, so the decoder's
// surfaces are recycled instead of piling up (without the pools VTDecoderXPCService grew to 5.3 GB on a 1080p60
// clip, 2026-11-29).
//
// Output: one JSON line per sampled frame on stdout:
//   {"t": seconds (presentation time of the frame), "frame": round(t * nominal fps),
//    "items": [{"text", "conf", "box": [x0, y0, x1, y1], "angle": degrees, "words": [{"text", "box"}]}],
//    "faces": [[x0, y0, x1, y1], ...]}
// Boxes are normalised to the frame (0-1) with y measured from the TOP. `words` splits the recognised line on
// whitespace and gives each word Vision's own box for that substring. `squash` (only on items from a --squash pass)
// is the vertical scale the frame was recognised at: tall condensed display type reads far better squashed, and
// normalised boxes need no remapping. The passes overlap; the reader de-duplicates. `angle` is the line's baseline angle
// (counter-clockwise positive, aspect-corrected). `faces` are Vision face rectangles (VNDetectFaceRectanglesRequest),
// omitted with --no-faces. Recognition: accurate level, no language correction (lyric fragments and names stay
// as written), minimum text height --min-height of the frame height (small, so tiny body text is found).
// A request that fails is retried with a fresh request object; from the second failure on, every request runs on the
// CPU for the rest of the run (the Neural Engine refuses Vision's models with e5rtError 13 when the process runs at
// utility QoS under `heavy` and load: seen on every sample on 2026-11-29); --cpu starts on the CPU. A sample Vision
// still gives up on is printed with an "error" field (and whatever passes succeeded) instead of ending the run. A one-line JSON summary goes to
// stderr at the end; fatal errors (unreadable video) go to stderr with exit 1.

// The JSON this prints, versioned: captionstudy.py keys its OCR cache on this number, not on the source text, so
// edits that leave the output as it was (memory, speed, comments) keep the cache. Bump it when the output changes.
let outputVersion = 1

import AVFoundation
import CoreImage
import CoreML
import CoreVideo
import Foundation
import Vision

struct Options {
    var video = ""
    var start = 0.0
    var end = -1.0
    var fps = 15.0
    var minHeight: Float = 0.008
    var level = "accurate"
    var faces = true
    var squash: [Double] = []
    var duration = -1.0
    var cpu = false
}

func fail(_ msg: String) -> Never {
    FileHandle.standardError.write(("vision_text: " + msg + "\n").data(using: .utf8)!)
    exit(1)
}

func parseArgs() -> Options {
    var o = Options()
    var args = Array(CommandLine.arguments.dropFirst())
    func value(_ flag: String) -> String {
        guard !args.isEmpty else { fail("\(flag) needs a value") }
        return args.removeFirst()
    }
    func number<T: LosslessStringConvertible>(_ flag: String) -> T {
        guard let v = T(value(flag)) else { fail("bad value for \(flag)") }
        return v
    }
    while !args.isEmpty {
        let a = args.removeFirst()
        switch a {
        case "--start": o.start = number(a)
        case "--end": o.end = number(a)
        case "--duration": o.duration = number(a)
        case "--fps": o.fps = number(a)
        case "--min-height": o.minHeight = number(a)
        case "--level": o.level = value(a)
        case "--no-faces": o.faces = false
        case "--cpu": o.cpu = true
        case "--squash":
            o.squash = value(a).split(separator: ",").map { s in
                guard let v = Double(s), v > 0, v <= 1 else { fail("bad value for --squash") }
                return v
            }
        case "-h", "--help":
            print("usage: vision_text VIDEO [--fps 15] [--start S] [--end E | --duration D] [--min-height 0.008] "
                + "[--level accurate|fast] [--squash 0.4,...] [--no-faces] [--cpu]")
            exit(0)
        default:
            if a.hasPrefix("--") || !o.video.isEmpty { fail("unexpected argument \(a)") }
            o.video = a
        }
    }
    if o.video.isEmpty { fail("VIDEO is required") }
    if o.duration > 0 { o.end = o.start + o.duration }
    if o.fps <= 0 { fail("--fps must be > 0") }
    if o.level != "accurate" && o.level != "fast" { fail("--level must be accurate or fast") }
    return o
}

// MARK: - source

let opt = parseArgs()
let t0 = Date()
let asset = AVURLAsset(url: URL(fileURLWithPath: opt.video))

struct Source {
    let track: AVAssetTrack
    let natural: CGSize
    let transform: CGAffineTransform
    let duration: Double
    let frameRate: Double
    let composition: AVVideoComposition?  // set when the track is rotated: renders upright frames
}

func loadSource() -> Source {
    let sem = DispatchSemaphore(value: 0)
    var result: Source?
    var err: Error?
    Task {
        do {
            let tracks = try await asset.loadTracks(withMediaType: .video)
            guard let tr = tracks.first else { throw NSError(domain: "no video track", code: 2) }
            let (size, transform, rate) = try await tr.load(.naturalSize, .preferredTransform, .nominalFrameRate)
            let dur = try await asset.load(.duration)
            let comp = transform.isIdentity ? nil : try await AVVideoComposition.videoComposition(withPropertiesOf: asset)
            result = Source(track: tr, natural: size, transform: transform, duration: dur.seconds,
                            frameRate: rate > 0 ? Double(rate) : 30, composition: comp)
        } catch { err = error }
        sem.signal()
    }
    sem.wait()
    if let r = result { return r }
    fail("cannot read \(opt.video): \(err.map { "\($0)" } ?? "unknown error")")
}

let source = loadSource()
let track = source.track
let upright = source.natural.applying(source.transform)
let frameW = Double(abs(upright.width)), frameH = Double(abs(upright.height))
let end = opt.end < 0 ? source.duration : min(opt.end, source.duration + 1.0 / opt.fps)
let expected = max(0, Int(((end - opt.start) * opt.fps).rounded()))
if expected == 0 { fail("empty span \(opt.start)-\(end)") }

guard let reader = try? AVAssetReader(asset: asset) else { fail("cannot open a reader on \(opt.video)") }
let pixelSettings: [String: Any] = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
let output: AVAssetReaderOutput
if let comp = source.composition {
    let vco = AVAssetReaderVideoCompositionOutput(videoTracks: [track], videoSettings: pixelSettings)
    vco.videoComposition = comp
    output = vco
} else {
    output = AVAssetReaderTrackOutput(track: track, outputSettings: pixelSettings)
}
output.alwaysCopiesSampleData = false
reader.add(output)
let readStart = max(0, opt.start - 0.5)
reader.timeRange = CMTimeRange(start: CMTime(seconds: readStart, preferredTimescale: 600_000),
                               end: CMTime(seconds: end + 1.0, preferredTimescale: 600_000))
if !reader.startReading() { fail("reader failed: \(reader.error.map { "\($0)" } ?? "?")") }

// MARK: - Vision

var cpuOnly = opt.cpu

/// Every compute stage of `r` on the CPU (when cpuOnly).
func placed<R: VNRequest>(_ r: R) -> R {
    guard cpuOnly, let stages = try? r.supportedComputeStageDevices else { return r }
    for (stage, devices) in stages {
        if let cpu = devices.first(where: { if case .cpu = $0 { return true } else { return false } }) {
            r.setComputeDevice(cpu, for: stage)
        }
    }
    return r
}

func makeTextRequest() -> VNRecognizeTextRequest {
    let r = VNRecognizeTextRequest()
    r.recognitionLevel = opt.level == "fast" ? .fast : .accurate
    r.usesLanguageCorrection = false
    r.recognitionLanguages = ["en-US"]
    r.automaticallyDetectsLanguage = false
    r.minimumTextHeight = opt.minHeight
    return placed(r)
}
var textRequest = makeTextRequest()
// one context for every squash pass (a handler made from a CIImage otherwise builds its own, with its own caches)
let ciContext = CIContext(options: [.cacheIntermediates: false])
var faceRequest = placed(VNDetectFaceRectanglesRequest())
let maxTries = 4
var failedSamples = 0

/// perform with retries: the Neural Engine runtime sometimes fails one request (e5rtError ... 13, seen when the
/// process was paused under load); a fresh request object and a short wait recover it. nil = gave up.
func performRetrying(_ make: () -> VNImageRequestHandler, faces: Bool) -> String? {
    var last = ""
    for attempt in 0..<maxTries {
        do {
            try autoreleasepool {
                try make().perform(faces ? [textRequest, faceRequest] : [textRequest])
            }
            return nil
        } catch {
            last = "\(error)"
            FileHandle.standardError.write("vision_text: retry \(attempt + 1) after: \(last)\n".data(using: .utf8)!)
            if attempt >= 1 && !cpuOnly {
                cpuOnly = true
                FileHandle.standardError.write("vision_text: switching to the CPU for the rest of the run\n".data(using: .utf8)!)
            }
            Thread.sleep(forTimeInterval: 0.25 * Double(attempt + 1))
            textRequest = makeTextRequest()
            faceRequest = placed(VNDetectFaceRectanglesRequest())
        }
    }
    return last
}

func r4(_ v: Double) -> Double { (v * 10000).rounded() / 10000 }

/// Vision's normalised rect (origin bottom-left) as [x0, y0, x1, y1] with y from the top.
func topBox(_ r: CGRect) -> [Double] {
    let x0 = max(0, min(1, Double(r.minX))), x1 = max(0, min(1, Double(r.maxX)))
    let y0 = max(0, min(1, 1 - Double(r.maxY))), y1 = max(0, min(1, 1 - Double(r.minY)))
    return [r4(x0), r4(y0), r4(x1), r4(y1)]
}

var lastPTS = -1.0
var printed = 0
var itemsTotal = 0
var visionSeconds = 0.0
let stdout = FileHandle.standardOutput

/// The recognised lines of the last perform of `req`, tagged with the pass's vertical scale (1 = the frame as is).
func collect(_ req: VNRecognizeTextRequest, squash: Double) -> [[String: Any]] {
    var items: [[String: Any]] = []
    for obs in req.results ?? [] {
        guard let cand = obs.topCandidates(1).first else { continue }
        let text = cand.string
        if text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { continue }
        var words: [[String: Any]] = []
        var idx = text.startIndex
        while idx < text.endIndex {
            while idx < text.endIndex && text[idx].isWhitespace { idx = text.index(after: idx) }
            if idx >= text.endIndex { break }
            var j = idx
            while j < text.endIndex && !text[j].isWhitespace { j = text.index(after: j) }
            var w: [String: Any] = ["text": String(text[idx..<j])]
            if let rect = try? cand.boundingBox(for: idx..<j) {
                w["box"] = topBox(rect.boundingBox)
            }
            words.append(w)
            idx = j
        }
        // normalised coordinates are the same in a squashed image; the angle is measured in source pixels
        let dx = Double(obs.topRight.x - obs.topLeft.x) * frameW
        let dy = Double(obs.topRight.y - obs.topLeft.y) * frameH  // Vision y points up: positive = rising
        let angle = (atan2(dy, dx) * 180 / Double.pi * 10).rounded() / 10
        var item: [String: Any] = ["text": text, "conf": r4(Double(cand.confidence)), "box": topBox(obs.boundingBox),
                                   "angle": angle, "words": words]
        if squash != 1 { item["squash"] = squash }
        items.append(item)
    }
    return items
}

func emit(_ buf: CVPixelBuffer, pts: Double) {
    if pts == lastPTS { return }  // the same source frame picked again: recognised once
    lastPTS = pts
    autoreleasepool { recognise(buf, pts: pts) }
}

func recognise(_ buf: CVPixelBuffer, pts: Double) {
    let tv = Date()
    var errors: [String] = []
    var items: [[String: Any]] = []
    var faces: [[Double]] = []
    if let err = performRetrying({ VNImageRequestHandler(cvPixelBuffer: buf, orientation: .up,
                                                         options: [.ciContext: ciContext]) },
                                 faces: opt.faces) {
        errors.append(err)
    } else {
        items = collect(textRequest, squash: 1)
        faces = (faceRequest.results ?? []).map { topBox($0.boundingBox) }
    }
    // Squashed passes: ultra-condensed / vertically stretched display type (a word stretched to fill the frame
    // height) reads as garbage at its own proportions; scaled down vertically it is ordinary type again.
    if !opt.squash.isEmpty {
        let base = CIImage(cvPixelBuffer: buf)
        for f in opt.squash {
            let img = base.transformed(by: CGAffineTransform(scaleX: 1, y: CGFloat(f)))
            if let err = performRetrying({ VNImageRequestHandler(ciImage: img, orientation: .up,
                                                                 options: [.ciContext: ciContext]) },
                                         faces: false) {
                errors.append("squash \(f): " + err)
            } else {
                items += collect(textRequest, squash: f)
            }
        }
    }
    visionSeconds += Date().timeIntervalSince(tv)
    var line: [String: Any] = ["t": r4(pts), "frame": Int((pts * source.frameRate).rounded()), "items": items]
    if opt.faces {
        line["faces"] = faces
    }
    if !errors.isEmpty {  // a sample Vision gave up on: printed with what it has, never a dead run
        line["error"] = errors.joined(separator: "; ")
        failedSamples += 1
    }
    guard let data = try? JSONSerialization.data(withJSONObject: line, options: [.sortedKeys]) else {
        fail("cannot encode JSON at \(pts)s")
    }
    stdout.write(data)
    stdout.write("\n".data(using: .utf8)!)
    printed += 1
    itemsTotal += items.count
    if printed % 150 == 0 {
        let el = Int(Date().timeIntervalSince(t0))
        FileHandle.standardError.write("vision_text: \(printed)/\(expected) samples, t=\(r4(pts)) s, \(el) s\n".data(using: .utf8)!)
    }
}

// MARK: - nearest-frame sampling over the stream (as vision_matte)

// Only the previous frame is kept (it may be nearer the next target than the current one); every other sample
// buffer is released at the end of its loop step, with that step's autorelease pool.
var prev: (CMSampleBuffer, Double)?
var k = 0
let eps = 1e-3
func target(_ i: Int) -> Double { opt.start + Double(i) / opt.fps }

var streamEnded = false
while k < expected && !streamEnded {
    autoreleasepool {
        guard let sample = output.copyNextSampleBuffer() else {
            streamEnded = true
            return
        }
        guard let buf = CMSampleBufferGetImageBuffer(sample) else { return }
        let pts = CMSampleBufferGetPresentationTimeStamp(sample).seconds
        if pts < opt.start - eps { return }
        while k < expected && target(k) <= pts + eps {
            if let (pbuf, ppts) = prev, target(k) - ppts < pts - target(k) {
                emit(CMSampleBufferGetImageBuffer(pbuf)!, pts: ppts)
            } else {
                emit(buf, pts: pts)
            }
            k += 1
        }
        prev = (sample, pts)  // replaces (and so releases) the frame before it
    }
}
if let (pbuf, ppts) = prev {
    let hold = 1.0 / source.frameRate
    while k < expected && target(k) - ppts < hold + eps {
        autoreleasepool { emit(CMSampleBufferGetImageBuffer(pbuf)!, pts: ppts) }
        k += 1
    }
}
prev = nil
reader.cancelReading()
if printed == 0 { fail("no frames decoded in \(opt.start)-\(end)") }

let summary: [String: Any] = [
    "frames": printed, "expected": expected, "items": itemsTotal, "source": [Int(frameW), Int(frameH)],
    "frame_rate": source.frameRate, "duration": source.duration, "fps": opt.fps, "start": opt.start, "end": end,
    "level": opt.level, "min_height": Double(opt.minHeight), "squash": opt.squash,
    "elapsed": (Date().timeIntervalSince(t0) * 1000).rounded() / 1000,
    "vision_seconds": (visionSeconds * 1000).rounded() / 1000, "failed_samples": failedSamples,
    "output_version": outputVersion, "cpu": cpuOnly,
]
if let json = try? JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys]) {
    FileHandle.standardError.write(json)
    FileHandle.standardError.write("\n".data(using: .utf8)!)
}
