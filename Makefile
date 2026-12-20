# Use the physical checkout path, even when entered through a symlink.
# Explicit COMPOSE_PROJECT_NAME (including .env) still wins.
# Never prune other containers as a side effect of an update.
override export COMPOSE_REMOVE_ORPHANS := false
COMPOSE = docker compose --project-directory "$(realpath .)" -f compose.yaml $(if $(filter 1,$(GPU)),-f compose.gpu.yaml) $(if $(wildcard .motion-managed.compose.json),-f .motion-managed.compose.json)
ALL = $(COMPOSE) --profile generation --profile recognition
CAPTURE = VIDEO_ENABLED=1 $(COMPOSE) --profile capture
EVERY = $(ALL) --profile capture
ALL_CAPTURE = VIDEO_ENABLED=1 $(EVERY)
.PHONY: init modules voice-module prepare-model-dir up up-api up-generation up-recognition down logs status test update config
init:
	sh docker-init.sh
voice-module:
	@# A source ZIP cannot store a Git gitlink; fail with a useful migration hint.
	@git ls-files --stage -- backends/voice-to-vrma | grep -q '^160000 ' || { echo "Missing voice-to-vrma gitlink: use a Git clone of the current repository." >&2; exit 1; }
	git submodule update --init --recursive -- backends/voice-to-vrma
	@test -f backends/voice-to-vrma/pyproject.toml
modules: voice-module
	git submodule update --init --recursive
# The default recognition bind mount must exist even when reusing an old .env.
# Explicit custom VRMA_MODEL_DIR paths remain subject to Compose validation.
prepare-model-dir:
	mkdir -p models
up: modules prepare-model-dir
	@extra=$$($(ALL) config --format json | python3 motion_api/video_env.py --profile) && \
	  $(ALL) $$extra up -d --build
up-api: voice-module
	sh tools/compose-up-service.sh motion-api $(EVERY)
up-generation: voice-module
	git submodule update --init backends/text-to-vrma
	sh tools/compose-up-service.sh text-to-vrma $(EVERY)
up-recognition: voice-module prepare-model-dir
	git submodule update --init backends/vrma-to-text
	sh tools/compose-up-service.sh vrma-to-text $(EVERY)
capture-module:
	@git ls-files --stage -- backends/video-to-vrma | grep -q '^160000 ' || { echo "Missing video-to-vrma gitlink; use a recursive Git clone." >&2; exit 1; }
	git submodule update --init --recursive -- backends/video-to-vrma
	@test -f backends/video-to-vrma/Dockerfile
capture-config:
	@$(CAPTURE) config --format json | python3 motion_api/video_env.py --require-local
up-capture: voice-module capture-module capture-config
	VIDEO_ENABLED=1 $(EVERY) up -d --build --no-deps motion-api video-to-vrma
up-all: modules capture-module capture-config prepare-model-dir
	$(ALL_CAPTURE) up -d --build
down:
	$(EVERY) down
logs:
	$(EVERY) logs -f
status:
	$(EVERY) ps
config:
	@set -eu; config=$$($(EVERY) config --format json); \
	  printf '%s\n' "$$config" | python3 motion_api/voice_env.py; \
	  printf '%s\n' "$$config" | python3 motion_api/video_env.py
test:
	$(COMPOSE) exec -T motion-api python -m motion_api.smoke
update:
	git pull --ff-only
	git submodule sync --recursive
	git submodule update --init --recursive

.PHONY: test-mcp
test-mcp:
	$(COMPOSE) exec -T motion-api python -m motion_api.mcp_smoke

.PHONY: capture-module capture-config up-capture up-all

.PHONY: build-ui test-ui
build-ui:
	cd web && npm ci --no-audit --no-fund && npm run build:ui
test-ui:
	cd web && npm test

.PHONY: apply-settings
# Export trusted, allowlisted startup settings from the running API. No Docker socket in the web service.
apply-settings:
	@set -eu; umask 077; tmp=$$(mktemp .motion-managed.XXXXXX); trap 'rm -f "$$tmp"' EXIT; \
	  $(COMPOSE) exec -T motion-api python -m motion_api.settings export-compose > "$$tmp"; \
	  python3 -c 'import json,sys; assert isinstance(json.load(open(sys.argv[1]))["services"],dict)' "$$tmp"; \
	  mv "$$tmp" .motion-managed.compose.json; \
	  echo 'Managed configuration saved; run your normal make up / make up-all (GPU=1 as applicable).'

.PHONY: help
help:
	@printf '%s\n' \
	  'Setup:      make init; make config' \
	  'Start:      make up | make up-all | make up-api' \
	  'Partial:    make up-generation | make up-recognition | make up-capture' \
	  'GPU:        add GPU=1 to enable GPU recognition; select devices in .env' \
	  'Operations: make status | make logs | make down' \
	  'Update:     make update; rerun the original start command' \
	  'Settings:   make apply-settings; redeploy as needed' \
	  'Checks:     make test | make test-mcp (running services)' \
	  'Development: make build-ui | make test-ui; python -m pytest -q' \
	  'Guides:     README.md / README.en.md / docs/setup.md'
