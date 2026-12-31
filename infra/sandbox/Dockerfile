FROM openpolicyagent/conftest:v0.71.1@sha256:0e77cdf7c1fcde035f3c579e4aaa6664ee2a8be5777eaa9af9f520cdd02280c0 AS conftest

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS fetch
COPY fetch.py versions.json /src/
RUN --mount=type=secret,id=ca,target=/run/ca.crt \
    if [ -s /run/ca.crt ]; then export SSL_CERT_FILE=/run/ca.crt; fi; \
    python /src/fetch.py /src/versions.json /out

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
COPY requirements.txt /tmp/requirements.txt
RUN --mount=type=secret,id=ca,target=/run/ca.crt --mount=type=cache,target=/root/.cache/pip \
    if [ -s /run/ca.crt ]; then export PIP_CERT=/run/ca.crt; fi; \
    n=0; until pip install --timeout 60 --require-hashes --only-binary :all: -r /tmp/requirements.txt; \
    do n=$((n + 1)); [ $n -lt 5 ] || exit 1; sleep 5; done; \
    useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sandbox \
    && install -d -o 10001 -g 10001 /state
COPY --from=fetch /out/bin/terraform /usr/local/bin/terraform
COPY --from=fetch /out/providers /opt/terraform/providers
COPY --from=conftest /usr/local/bin/conftest /usr/local/bin/conftest
COPY terraformrc /etc/terraformrc
COPY links.py lookups.py stages.py watching.py ask.py versions.json /opt/pulli/
ENV TF_CLI_CONFIG_FILE=/etc/terraformrc \
    TF_IN_AUTOMATION=1 \
    TF_INPUT=0 \
    CHECKPOINT_DISABLE=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/work
USER 10001:10001
WORKDIR /work
ENTRYPOINT ["python", "/opt/pulli/stages.py"]
