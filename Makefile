DOMAIN ?= $(shell sed -n 's/^DOMAIN=//p' .env 2>/dev/null | tail -1)

.PHONY: start up gui fix-perms doctor down logs ps backup update upgrade audit test 2fa-code check-env trust-ca check-tls ports check-auth check-cert reset-2fa recover-2fa uninstall purge initial vpn vpn-off

ENV_GUARD = @test -f .env || { echo "Нет .env — запусти ./install.sh"; exit 1; }

start:
	./start.sh

up:
	$(ENV_GUARD)
	docker compose up -d --build
	bash scripts/pod-sync.sh

down:
	$(ENV_GUARD)
	docker compose down

logs:
	$(ENV_GUARD)
	docker compose logs -f --tail=200

ps:
	$(ENV_GUARD)
	docker compose ps

check-env:
	./scripts/check-env.sh

backup:
	./backup.sh

update:
	./update.sh

upgrade:
	./scripts/upgrade.sh

vpn:
	$(ENV_GUARD)
	./vpn.sh

vpn-off:
	$(ENV_GUARD)
	./vpn.sh --off

audit:
	./scripts/audit-secrets.sh

test:
	python3 -m unittest discover -s tests -v

2fa-code:
	./scripts/2fa-code.sh

trust-ca:
	./scripts/trust-local-ca.sh $(DOMAIN)

check-tls:
	./scripts/check-tls.sh

ports:
	./scripts/ports.sh

check-auth:
	./scripts/check-auth.sh

check-cert:
	./scripts/check-cert.sh

reset-2fa:
	./scripts/reset-2fa.sh

recover-2fa:
	./scripts/2fa-recover.sh $(USER)

uninstall:
	./scripts/uninstall.sh

fix-perms:
	./scripts/fix-perms.sh

doctor:
	./scripts/doctor.sh

purge:
	./scripts/uninstall.sh --purge-repo

initial:
	./initial.sh

deploy:
	./deploy-remote.sh $(HOST) $(DOMAIN) $(EMAIL)

gui:
	$(ENV_GUARD)
	docker compose --profile gui up -d --build
	POD_SYNC_GUI=1 bash scripts/pod-sync.sh
