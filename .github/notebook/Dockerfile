# syntax=docker/dockerfile:1.7
# Re-executes an experiment folder's analysis.ipynb with no network access (docker run --network none). pip runs only
# at build time, from requirements.lock: exact versions and a SHA-256 hash for every package. The same lock is the
# requirements.txt of every experiment folder.
# Build from the repository root:
#   docker build -f .github/notebook/Dockerfile --build-arg LOCK=requirements.lock -t notebook:ci .github/notebook
# LOCK is the path of the lock inside the build context (the default is the layout where this file was written).
# The base image is pinned by digest; updating it means changing the digest and regenerating the lock on purpose.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ARG LOCK=docker/notebook/requirements.lock

RUN groupadd -g 1000 exp && useradd -u 1000 -g 1000 -m -s /usr/sbin/nologin exp
COPY ${LOCK} /tmp/requirements.lock
RUN pip install --no-cache-dir --no-deps --require-hashes -r /tmp/requirements.lock \
 && python -m ipykernel install --name python3 --display-name "Python 3" \
 && rm /tmp/requirements.lock

# no network and no writes outside /tmp and /work: matplotlib, IPython and Jupyter keep config and cache in /tmp
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLBACKEND=Agg MPLCONFIGDIR=/tmp/mpl \
    JUPYTER_RUNTIME_DIR=/tmp/jupyter-runtime JUPYTER_DATA_DIR=/tmp/jupyter-data IPYTHONDIR=/tmp/ipython \
    SOURCE_DATE_EPOCH=0
USER 1000:1000
WORKDIR /work
ENTRYPOINT ["jupyter", "nbconvert"]
