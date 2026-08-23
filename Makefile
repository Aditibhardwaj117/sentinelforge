setup-sandbox:
	docker build -t sentinelforge-sandbox:latest -f sandbox/Dockerfile .

check:
	python -m compileall -q backend/app backend/tests
	pytest -q backend/tests
	python eval/run_eval.py

test:
	pytest -q backend/tests

eval:
	python eval/run_eval.py
