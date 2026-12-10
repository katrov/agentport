.PHONY: up gui down logs ps backup update initial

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

initial:
	./initial.sh

deploy:
	./deploy-remote.sh $(HOST) $(DOMAIN) $(EMAIL)

gui:
	docker compose --profile gui up -d --build
