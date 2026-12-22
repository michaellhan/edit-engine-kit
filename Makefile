PY := .venv/bin/python
EE := .venv/bin/edit-engine
PYTEST_ARGS ?= -q

.PHONY: setup update test test-fast test-python test-e2e test-gemini typecheck lint demo synth studio clean

setup:            ## install everything (Homebrew tools, Python venv, Remotion); safe to re-run
	./setup.sh

test: test-fast typecheck   ## unit tests (python + ts) and typecheck

test-fast: test-python
	cd remotion && npx vitest run

test-python:       ## local Python checks, also discovered by Switchboard via npm test
	mkdir -p work/cache/numba
	PYTHONPATH="$(CURDIR)/src" NUMBA_CACHE_DIR="$(CURDIR)/work/cache/numba" $(PY) -m pytest $(PYTEST_ARGS)

typecheck:
	cd remotion && npx tsc --noEmit

test-e2e:         ## full render through Remotion + output verification (slow; run under `calm`)
	$(PY) -m pytest -q -m e2e

test-gemini:      ## live Gemini API smoke test (needs GEMINI_API_KEY; ~3 calls, cached afterwards)
	$(PY) -m pytest -q -m gemini

lint:
	$(PY) -m ruff check src tests

synth:
	$(EE) synth

demo:             ## synthesize assets if missing and render output/demo-corporate_dystopia.mp4
	$(EE) demo

studio:
	cd remotion && npm run studio

clean:
	rm -rf work/jobs output/*.mp4

update:           ## get Michael's latest engine, then refresh what changed
	git pull --rebase --autostash
	./setup.sh
