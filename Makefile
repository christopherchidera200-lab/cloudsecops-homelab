# Lab Makefile: thin wrappers only. Run from the repository root.
# RECIPEPREFIX lets recipes start with ">" instead of a tab.
.RECIPEPREFIX := >
.PHONY: help up down status logs ports reset check

help:
> @echo "make up      - start Floci (loopback only)"
> @echo "make down    - stop and remove Floci"
> @echo "make status  - show container state"
> @echo "make logs    - show recent Floci logs"
> @echo "make ports   - show the published port binding"
> @echo "make reset   - stop, remove and start Floci again (all emulator state is lost)"
> @echo "make check   - run the isolation check in a lab shell"

up:
> docker compose up -d floci

down:
> docker compose down

status:
> docker compose ps

logs:
> docker compose logs --tail=50 floci

ports:
> docker port floci

reset: down up

check:
> bash -c 'source scripts/lab-env.sh && bash scripts/check-isolation.sh'
