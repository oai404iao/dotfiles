# Keep the desktop session Chinese while making all interactive CLI locale
# categories English.
unset LC_ALL LC_ADDRESS LC_COLLATE LC_CTYPE LC_IDENTIFICATION LC_MEASUREMENT
unset LC_MESSAGES LC_MONETARY LC_NAME LC_NUMERIC LC_PAPER LC_TELEPHONE LC_TIME
LANG="en_US.UTF-8"
LANGUAGE="en_US:en"

export LANG
export LANGUAGE

# Let Niri launch GUI apps with the desktop environment, not this shell's.
if [ -n "${NIRI_SOCKET-}" ] && command -v niri >/dev/null 2>&1; then
    gui() {
        niri msg action spawn -- "$@"
    }
fi

if GPG_TTY=$(tty 2>/dev/null); then
    export GPG_TTY
else
    unset GPG_TTY
fi
