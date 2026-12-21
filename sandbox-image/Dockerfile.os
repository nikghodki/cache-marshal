# Derived OpenClaw sandbox image for the Cache Marshal.
#
# WHY a derived layer: the base openclaw-sandbox image runs as USER sandbox,
# which cannot create directories at /. Sandboxed turns then die with
#   mkdir: cannot create directory '/sandbox': Permission denied
# The OpenShell backend expects two workspace roots (/sandbox, /agent);
# pre-create them with correct ownership and the turns run clean.
#
# BUILD:
#   1) base image (OpenClaw's builder):
#        bash "$(npm root -g)/openclaw/scripts/sandbox-image-build.sh"
#      -> openclaw-sandbox:trixie-slim
#   2) this layer:
#        docker build -t openclaw-sandbox:trixie-slim-os -f Dockerfile.os .
#
# Then reference the tag in the OpenClaw plugin config:
#   plugins.entries.openshell.config.from = "openclaw-sandbox:trixie-slim-os"
# (the plugin default "openclaw" is NOT a pullable image — Docker 404.)

FROM openclaw-sandbox:trixie-slim

USER root
RUN mkdir -p /sandbox /agent && chown sandbox:sandbox /sandbox /agent

USER sandbox
