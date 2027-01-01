#!/usr/bin/env bash
set -euo pipefail
[[ $(uname -sm) == "Linux x86_64" ]]
tools="${RUNNER_TEMP:?}/security-tools"
mkdir -p "$tools"
cd "$tools"
fetch() {
  curl -fsSL --retry 3 "https://github.com/$1" -o package.tgz
  echo "$2  package.tgz" | sha256sum -c -
  tar -xzf package.tgz "$3"
  rm package.tgz
}
fetch gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb gitleaks
fetch aquasecurity/trivy/releases/download/v0.75.0/trivy_0.75.0_Linux-64bit.tar.gz c6e65abddb348e25f10549df887045629cf28cc72453cd1c63acb717316b3f3f trivy
echo "$tools" >> "$GITHUB_PATH"
