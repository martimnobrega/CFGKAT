FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

# 1. Install LLVM/Clang 14 and all developer tooling
RUN apt-get update && apt-get install -y \
    clang-14 \
    libclang-14-dev \
    llvm-14 \
    bear \
    cmake \
    build-essential \
    git \
    python3 \
    python3-pip \
    linux-libc-dev \
    && rm -rf /var/lib/apt/lists/*

# 2. Make clang-14 the default clang/llvm on the system
RUN update-alternatives --install /usr/bin/clang clang /usr/bin/clang-14 100 && \
    update-alternatives --install /usr/bin/clang++ clang++ /usr/bin/clang++-14 100

# 3. Create the standard libclang.so symlink pointing to LLVM 14
RUN ln -sf /usr/lib/llvm-14/lib/libclang.so /usr/lib/libclang.so && ldconfig

# 4. Pin Python's clang bindings to match LLVM 14 exactly
RUN pip3 install --no-cache-dir "clang==14.*"

WORKDIR /workspace

CMD ["/bin/bash"]
