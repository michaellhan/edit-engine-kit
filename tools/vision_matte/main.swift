// vision_matte: per-frame person matte from Apple Vision (VNGeneratePersonSegmentationRequest, Neural Engine).
//
//   vision_matte VIDEO --start S --end E --out OUT.npy [--fps 30] [--quality fast|balanced|accurate]
//                [--max-side N] [--mode person|subject]
//
// --mode subject: Vision's subject lift (VNGenerateForegroundInstanceMaskRequest, macOS 14), every foreground
// instance in one soft mask. Unlike the person matte it also finds drawn characters (anime, manga, game art):
// the person request returned 0-1.5% coverage on anime frames where a character filled the shot. --quality is
// ignored there (the request has one level); a frame with no subject gets an empty mask.
//
// Frames are sampled at t_k = start + k/fps, k = 0 ..< round((end - start) * fps): each takes the decoded frame
// nearest t_k among frames at or after `start` (ffmpeg's `-ss start -i ... -vf fps=` sampling, which is how
// prep.py cuts clip proxies, so mask k lines up with proxy frame k). A source frame picked twice (24 fps source,
// 30 fps masks) is segmented once. The track's preferred transform is applied (masks are upright).
//
// Output: OUT.npy, a NumPy .npy file (format 1.0) holding a uint8 array (frames, height, width): 255 = person.
// Its header is a fixed 128 bytes, written first with the expected frame count and rewritten at the end with the
// real one, so the frames stream to disk and `np.load(OUT, mmap_mode="r")` works. Vision's mask has its own
// fixed aspect; it is resampled to the source frame's aspect, long side = min(the mask's native long side,
// the source's long side, --max-side). One JSON line on stdout summarises the run; errors go to stderr, exit 1.

import AVFoundation
import Accelerate
import CoreVideo
import Foundation
import Vision

struct Options {
    var video = ""
    var start = 0.0
    var end = -1.0
    var fps = 30.0
    var out = ""
    var quality = "balanced"
    var maxSide = 0
    var mode = "person"
}

func fail(_ msg: String) -> Never {
    FileHandle.standardError.write(("vision_matte: " + msg + "\n").data(using: .utf8)!)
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
        case "--fps": o.fps = number(a)
        case "--out": o.out = value(a)
        case "--quality": o.quality = value(a)
        case "--max-side": o.maxSide = number(a)
        case "--mode": o.mode = value(a)
        case "-h", "--help":
            print("usage: vision_matte VIDEO --start S --end E --out OUT.npy [--fps 30] "
                + "[--quality fast|balanced|accurate] [--max-side N] [--mode person|subject]")
            exit(0)
        default:
            if a.hasPrefix("--") || !o.video.isEmpty { fail("unexpected argument \(a)") }
            o.video = a
        }
    }
    if o.video.isEmpty || o.out.isEmpty { fail("VIDEO and --out are required") }
    if o.fps <= 0 { fail("--fps must be > 0") }
    if o.mode != "person" && o.mode != "subject" { fail("--mode must be person or subject") }
    return o
}

// MARK: - .npy writer with a fixed-size header

final class NpyWriter {
    let handle: FileHandle
    let height: Int, width: Int
    private(set) var frames = 0
    static let headerSize = 128

    init(path: String, height: Int, width: Int, expected: Int) throws {
        FileManager.default.createFile(atPath: path, contents: nil)
        guard let h = FileHandle(forWritingAtPath: path) else { throw NSError(domain: "npy", code: 1) }
        handle = h
        self.height = height
        self.width = width
        handle.write(NpyWriter.header(frames: expected, height: height, width: width))
    }

    static func header(frames: Int, height: Int, width: Int) -> Data {
        let dict = "{'descr': '|u1', 'fortran_order': False, 'shape': (\(frames), \(height), \(width)), }"
        var body = dict
        let pre = 10  // magic (6) + version (2) + header length (2)
        while (pre + body.utf8.count + 1) < headerSize { body += " " }
        body += "\n"
        var d = Data([0x93])
        d.append("NUMPY".data(using: .ascii)!)
        d.append(contentsOf: [1, 0])
        let n = UInt16(body.utf8.count)
        d.append(contentsOf: [UInt8(n & 0xff), UInt8(n >> 8)])
        d.append(body.data(using: .ascii)!)
        precondition(d.count == headerSize, "npy header overflow")
        return d
    }

    func append(_ bytes: UnsafeRawBufferPointer) {
        handle.write(Data(bytes))
        frames += 1
    }

    func finish() {
        handle.seek(toFileOffset: 0)
        handle.write(NpyWriter.header(frames: frames, height: height, width: width))
        handle.closeFile()
    }
}

// MARK: - mask handling

/// The mask resampled (vImage) to width x height, into `dst` (height * width bytes, tightly packed).
func resample(mask: CVPixelBuffer, into dst: UnsafeMutableRawPointer, width: Int, height: Int) {
    CVPixelBufferLockBaseAddress(mask, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(mask, .readOnly) }
    var src = vImage_Buffer(data: CVPixelBufferGetBaseAddress(mask),
                            height: vImagePixelCount(CVPixelBufferGetHeight(mask)),
                            width: vImagePixelCount(CVPixelBufferGetWidth(mask)),
                            rowBytes: CVPixelBufferGetBytesPerRow(mask))
    var out = vImage_Buffer(data: dst, height: vImagePixelCount(height), width: vImagePixelCount(width),
                            rowBytes: width)
    if Int(src.width) == width && Int(src.height) == height {
        for y in 0..<height {
            memcpy(dst + y * width, src.data! + y * src.rowBytes, width)
        }
        return
    }
    let err = vImageScale_Planar8(&src, &out, nil, vImage_Flags(kvImageNoFlags))
    if err != kvImageNoError { fail("vImageScale_Planar8 failed (\(err))") }
}

func outputSize(native: (Int, Int), frame: (Int, Int), maxSide: Int) -> (Int, Int) {
    let (fw, fh) = frame
    var long = min(max(native.0, native.1), max(fw, fh))  // never finer than the source itself
    if maxSide > 0 { long = min(long, maxSide) }
    if fw >= fh {
        return (long, max(1, Int((Double(long) * Double(fh) / Double(fw)).rounded())))
    }
    return (max(1, Int((Double(long) * Double(fw) / Double(fh)).rounded())), long)
}

// MARK: - main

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
let frameW = Int(abs(upright.width).rounded()), frameH = Int(abs(upright.height).rounded())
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
reader.add(output)
// Start a little early: frames are picked by nearest time among those at/after `start`.
let readStart = max(0, opt.start - 0.5)
reader.timeRange = CMTimeRange(start: CMTime(seconds: readStart, preferredTimescale: 600_000),
                               end: CMTime(seconds: end + 1.0, preferredTimescale: 600_000))
if !reader.startReading() { fail("reader failed: \(reader.error.map { "\($0)" } ?? "?")") }

let request = VNGeneratePersonSegmentationRequest()
switch opt.quality {
case "fast": request.qualityLevel = .fast
case "balanced": request.qualityLevel = .balanced
case "accurate": request.qualityLevel = .accurate
default: fail("--quality must be fast, balanced or accurate")
}
request.outputPixelFormat = kCVPixelFormatType_OneComponent8
let sequence = VNSequenceRequestHandler()
let subjectRequest = VNGenerateForegroundInstanceMaskRequest()
let subjectFallbackNative = (512, 384)  // mask size when the first frames have no subject (no native size yet)

/// Subject mode: every foreground instance's soft mask (Float32 at the request's native size) as an 8-bit
/// buffer; nil when Vision finds no subject in the frame.
func subjectMask(_ buf: CVPixelBuffer, pts: Double) -> CVPixelBuffer? {
    let handler = VNImageRequestHandler(cvPixelBuffer: buf, orientation: .up)
    do { try handler.perform([subjectRequest]) } catch { fail("Vision subject lift failed at \(pts)s: \(error)") }
    guard let obs = subjectRequest.results?.first, !obs.allInstances.isEmpty else { return nil }
    let soft: CVPixelBuffer
    do { soft = try obs.generateMask(forInstances: obs.allInstances) } catch { fail("subject mask failed at \(pts)s: \(error)") }
    let w = CVPixelBufferGetWidth(soft), h = CVPixelBufferGetHeight(soft)
    var out: CVPixelBuffer?
    CVPixelBufferCreate(nil, w, h, kCVPixelFormatType_OneComponent8, nil, &out)
    guard let o = out else { fail("cannot allocate a \(w)x\(h) mask") }
    CVPixelBufferLockBaseAddress(soft, .readOnly)
    CVPixelBufferLockBaseAddress(o, [])
    defer {
        CVPixelBufferUnlockBaseAddress(o, [])
        CVPixelBufferUnlockBaseAddress(soft, .readOnly)
    }
    var src = vImage_Buffer(data: CVPixelBufferGetBaseAddress(soft), height: vImagePixelCount(h),
                            width: vImagePixelCount(w), rowBytes: CVPixelBufferGetBytesPerRow(soft))
    var dst = vImage_Buffer(data: CVPixelBufferGetBaseAddress(o), height: vImagePixelCount(h),
                            width: vImagePixelCount(w), rowBytes: CVPixelBufferGetBytesPerRow(o))
    let err = vImageConvert_PlanarFtoPlanar8(&src, &dst, 1.0, 0.0, vImage_Flags(kvImageNoFlags))
    if err != kvImageNoError { fail("vImageConvert_PlanarFtoPlanar8 failed (\(err))") }
    return o
}

var writer: NpyWriter?
var outW = 0, outH = 0, nativeW = 0, nativeH = 0
var maskBytes = [UInt8]()
var lastMaskedPTS = -1.0
var segmented = 0
var empty = 0  // subject mode: segmented frames where Vision found no subject
var visionSeconds = 0.0

func emit(_ buf: CVPixelBuffer, pts: Double) {
    if pts != lastMaskedPTS {
        let tv = Date()
        var mask: CVPixelBuffer?
        if opt.mode == "subject" {
            mask = subjectMask(buf, pts: pts)
        } else {
            do {
                try sequence.perform([request], on: buf, orientation: .up)
            } catch { fail("Vision failed at \(pts)s: \(error)") }
            guard let m = request.results?.first?.pixelBuffer else { fail("Vision returned no mask at \(pts)s") }
            mask = m
        }
        visionSeconds += Date().timeIntervalSince(tv)
        if writer == nil {
            if let m = mask {
                nativeW = CVPixelBufferGetWidth(m)
                nativeH = CVPixelBufferGetHeight(m)
            } else {
                (nativeW, nativeH) = subjectFallbackNative
            }
            (outW, outH) = outputSize(native: (nativeW, nativeH), frame: (frameW, frameH), maxSide: opt.maxSide)
            maskBytes = [UInt8](repeating: 0, count: outW * outH)
            do { writer = try NpyWriter(path: opt.out, height: outH, width: outW, expected: expected) }
            catch { fail("cannot write \(opt.out)") }
        }
        if let m = mask {
            maskBytes.withUnsafeMutableBytes { resample(mask: m, into: $0.baseAddress!, width: outW, height: outH) }
        } else {
            for i in 0..<maskBytes.count { maskBytes[i] = 0 }  // no subject in this frame
            empty += 1
        }
        lastMaskedPTS = pts
        segmented += 1
    }
    maskBytes.withUnsafeBytes { writer!.append($0) }
}

// Nearest-frame sampling over a stream: `prev` is the last decoded frame at/after start.
var prev: (CMSampleBuffer, Double)?
var k = 0
let eps = 1e-3
func target(_ i: Int) -> Double { opt.start + Double(i) / opt.fps }

while k < expected, let sample = output.copyNextSampleBuffer() {
    guard let buf = CMSampleBufferGetImageBuffer(sample) else { continue }
    let pts = CMSampleBufferGetPresentationTimeStamp(sample).seconds
    if pts < opt.start - eps { continue }
    while k < expected && target(k) <= pts + eps {
        if let (pbuf, ppts) = prev, target(k) - ppts < pts - target(k) {
            emit(CMSampleBufferGetImageBuffer(pbuf)!, pts: ppts)
        } else {
            emit(buf, pts: pts)
        }
        k += 1
    }
    prev = (sample, pts)
}
// Past the last decoded frame: hold it for up to one source frame interval, then stop (end of video).
if let (pbuf, ppts) = prev {
    let hold = 1.0 / source.frameRate
    while k < expected && target(k) - ppts < hold + eps {
        emit(CMSampleBufferGetImageBuffer(pbuf)!, pts: ppts)
        k += 1
    }
}
reader.cancelReading()
guard let w = writer else { fail("no frames decoded in \(opt.start)-\(end)") }
w.finish()

let elapsed = Date().timeIntervalSince(t0)
let summary: [String: Any] = [
    "frames": w.frames, "expected": expected, "width": outW, "height": outH,
    "native": [nativeW, nativeH], "source": [frameW, frameH], "segmented": segmented,
    "quality": opt.quality, "mode": opt.mode, "empty": empty, "fps": opt.fps, "start": opt.start, "end": end,
    "elapsed": (elapsed * 1000).rounded() / 1000, "vision_seconds": (visionSeconds * 1000).rounded() / 1000,
]
let json = try JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys])
print(String(data: json, encoding: .utf8)!)
