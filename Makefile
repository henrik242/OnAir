# uv run creates and syncs .venv from uv.lock; --locked fails if the lock is stale.
RUN := uv run --locked

default: typecheck test
	$(RUN) python setup.py py2app
	# Universal wheels (e.g. PyObjC) bring Intel code along; drop it and re-sign.
	ditto --arch arm64 dist/OnAir.app dist/OnAir-arm64.app
	rm -rf dist/OnAir.app
	mv dist/OnAir-arm64.app dist/OnAir.app
	codesign --force --deep --sign - dist/OnAir.app

# Run from source using the project venv (the system Python has no rumps).
run:
	$(RUN) python OnAir.py

debug:
	$(RUN) python OnAir.py --debug

archive:
	cd dist && tar czvf OnAir.app.tgz *.app

clean:
	rm -rf dist build .venv

format:
	$(RUN) black .

typecheck:
	$(RUN) pyright

test:
	$(RUN) pytest -q

.PHONY: default run debug archive clean format typecheck test
