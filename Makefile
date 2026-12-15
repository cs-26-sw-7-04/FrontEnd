.PHONY: setup serve

setup:
	python3 setup_stack.py

serve:
	python3 setup_stack.py --serve-only
