comma := ,
# Your real database lives in Application Support (not Documents). Tests use their own throwaway copies.
export NSA_DB_PATH ?= $(HOME)/Library/Application Support/NSA Task Force/nsa.sqlite

.PHONY: setup backend frontend dev build mac-app dmg test test-slow report standard-access undo-bulk export check

setup:
	python3 -m venv .venv
	.venv/bin/pip install -r backend/requirements.lock.txt
	cd frontend && npm install && npx playwright install chromium

backend:
	.venv/bin/uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000

frontend:
	cd frontend && npm run dev

dev:
	$(MAKE) -j2 backend frontend

# The website as one set of files in frontend/dist. The Mapbox token comes from the root .env and is built in.
build:
	cd frontend && npm run build

# The Mac app (build/NSA Task Force.app) and the installer (build/NSA-Task-Force.dmg).
mac-app: build
	scripts/make-mac-app.sh

dmg: build mac-app
	scripts/make-dmg.sh

test:
	.venv/bin/pytest -m "not slow"
	cd frontend && npx tsc -b && npx playwright test

test-slow:
	.venv/bin/pytest -m slow

report:
	@f="$(FILE)"; case "$$f" in /*) p="$$f";; *) p="$(CURDIR)/$$f";; esac; cd backend && ../.venv/bin/python -m app.report "$$p" $(if $(ACCESS),--standard-access)

standard-access:
	cd backend && ../.venv/bin/python -m app.bulk apply "$(IMPORT)"

export:
	cd backend && ../.venv/bin/python -m app.exporter $(or $(MODE),ready) $(subst $(comma), ,$(IDS))

undo-bulk:
	cd backend && ../.venv/bin/python -m app.bulk undo "$(ACTION)"

check:
	@f="$(FILE)"; case "$$f" in /*) p="$$f";; *) p="$(CURDIR)/$$f";; esac; cd backend && ../.venv/bin/python -m app.contract "$$p"
