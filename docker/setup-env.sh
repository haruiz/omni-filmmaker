#!/bin/sh
# Create the local Compose configuration without overwriting existing secrets.
set -eu
cd "$(dirname "$0")/.."

if [ -e .env ]; then
    echo '.env already exists; keeping it unchanged.'
    exit 0
fi

umask 077
(set -C; cat .env.example > .env)
echo 'Created .env. Fill in the required settings before starting Compose.'
echo 'For production, replace the Mailpit SMTP settings with your real SMTP server.'
