FROM python:3.13-slim
WORKDIR /study
ENV PYTHONPATH=/study/src:/study PYTHONDONTWRITEBYTECODE=1 HYPOTHESIS_STORAGE_DIRECTORY=/tmp/hypothesis
COPY research/requirements-branches.txt research/
RUN python -m pip install --no-cache-dir -r research/requirements-branches.txt
COPY src/codeweaver/ src/codeweaver/
COPY research/branches.py research/discovery.py research/probes.py research/review.py research/
COPY research/external/*.py research/external/*.json research/external/
COPY research/oss/*.py research/oss/*.json research/oss/
COPY research/results/oss*.json research/results/expanded.json research/results/external.json research/results/branches.json research/results/discovery.json research/results/
COPY tests/__init__.py tests/
COPY tests/unit/__init__.py tests/unit/test_guided.py tests/unit/test_extension.py tests/unit/
USER 65534:65534
CMD ["python", "-m", "unittest", "tests.unit.test_guided", "tests.unit.test_extension"]
