.PHONY: up down logs ps backup update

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
