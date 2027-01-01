ARG PYTHON_VERSION=3.12
FROM rust:1-trixie AS rust
WORKDIR /format
RUN rustup component add clippy rustfmt
COPY Cargo.toml Cargo.lock README.md ./
COPY src src
COPY tests/formats.rs tests/formats.rs
RUN cargo fmt --all --check && cargo clippy --all-targets --locked -- -D warnings \
    && cargo test --locked && touch /checked

FROM python:${PYTHON_VERSION}-slim-trixie AS base
FROM base AS build
WORKDIR /src
COPY pyproject.toml .
RUN python -m venv /venv \
    && python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb')); \
print(*p['build-system']['requires'], *p['project']['optional-dependencies']['dev'], sep='\\n')" > /requirements.txt \
    && /venv/bin/pip install --no-cache-dir -r /requirements.txt
COPY README.md LICENSE ./
COPY retrochipformat retrochipformat
RUN /venv/bin/python -m build --no-isolation --outdir /dist \
    && /venv/bin/pip install --no-deps --force-reinstall /dist/*.whl

FROM base AS test
COPY --from=rust /checked /rust-checked
ENV PATH="/venv/bin:${PATH}"
COPY --from=build /venv /venv
COPY --from=build /dist /dist
WORKDIR /src
COPY pyproject.toml Cargo.toml README.md ./
COPY src src
COPY retrochipformat retrochipformat
COPY tools tools
COPY tests tests
CMD ["pytest", "tests/", "-n", "auto", "--dist=worksteal", "--cov=retrochipformat", "--cov-fail-under=86"]
