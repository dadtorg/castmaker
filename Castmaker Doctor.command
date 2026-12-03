#!/bin/sh
here="${0%/*}"
[ "$here" = "$0" ] && here="."
cd "$here" || exit 1
PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
export PATH
if [ -s "$HOME/.nvm/nvm.sh" ]; then . "$HOME/.nvm/nvm.sh" >/dev/null 2>&1; fi
if command -v npm >/dev/null 2>&1; then
  npm run doctor
else
  echo "Node.js is not installed. Install it from https://nodejs.org/en/download, then double-click this file again."
fi
echo
printf "Press Return to close this window."
read -r _
