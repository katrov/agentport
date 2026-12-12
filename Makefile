.PHONY: up gui down logs ps backup update upgrade audit test initial

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=200

ps:
	docker compose ps

backup:
	./backup.sh

update:
	./update.sh

upgrade:
	./scripts/upgrade.sh

audit:
	./scripts/audit-secrets.sh

test:
	python3 -m unittest discover -s tests -v

initial:
	./initial.sh

deploy:
	./deploy-remote.sh $(HOST) $(DOMAIN) $(EMAIL)

gui:
	docker compose --profile gui up -d --build
