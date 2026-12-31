# Shared development-tool locations. Keep this file fast and secret-free.

: "${XDG_CONFIG_HOME:=$HOME/.config}"
: "${XDG_CACHE_HOME:=$HOME/.cache}"
: "${XDG_DATA_HOME:=$HOME/.local/share}"
: "${XDG_STATE_HOME:=$HOME/.local/state}"

export XDG_CONFIG_HOME
export XDG_CACHE_HOME
export XDG_DATA_HOME
export XDG_STATE_HOME

: "${PI_CODING_AGENT_DIR:=$XDG_CONFIG_HOME/pi/agent}"
: "${PI_CODING_AGENT_SESSION_DIR:=$XDG_STATE_HOME/pi/agent/sessions}"
export PI_CODING_AGENT_DIR PI_CODING_AGENT_SESSION_DIR

: "${NPM_CONFIG_CACHE:=$XDG_CACHE_HOME/npm}"
: "${NPM_CONFIG_USERCONFIG:=$XDG_CONFIG_HOME/npm/npmrc}"
: "${NODE_REPL_HISTORY:=$XDG_STATE_HOME/node_repl_history}"
: "${PNPM_HOME:=$XDG_DATA_HOME/pnpm}"

: "${CARGO_HOME:=$XDG_DATA_HOME/cargo}"
: "${RUSTUP_HOME:=$XDG_DATA_HOME/rustup}"

: "${GOPATH:=$XDG_DATA_HOME/go}"
: "${GOMODCACHE:=$GOPATH/pkg/mod}"
: "${GOCACHE:=$XDG_CACHE_HOME/go-build}"

if [ -z "${JAVA_HOME-}" ] && [ -d /usr/lib/jvm/default ]; then
    JAVA_HOME="/usr/lib/jvm/default"
fi
: "${GRADLE_USER_HOME:=$XDG_DATA_HOME/gradle}"

java_preferences_option="-Djava.util.prefs.userRoot=$XDG_CONFIG_HOME/java"
case " ${_JAVA_OPTIONS-} " in
    *" -Djava.util.prefs.userRoot="*) ;;
    *) _JAVA_OPTIONS="${_JAVA_OPTIONS:+$_JAVA_OPTIONS }$java_preferences_option" ;;
esac
unset java_preferences_option

# Maven 3 has no user-home override, so redirect its regenerable repository
# and use an XDG settings file only when the machine provides one.
maven_repository_option="-Dmaven.repo.local=$XDG_CACHE_HOME/maven/repository"
case " ${MAVEN_ARGS-} " in
    *" -Dmaven.repo.local="*) ;;
    *) MAVEN_ARGS="${MAVEN_ARGS:+$MAVEN_ARGS }$maven_repository_option" ;;
esac
unset maven_repository_option

if [ -r "$XDG_CONFIG_HOME/maven/settings.xml" ]; then
    case " ${MAVEN_ARGS-} " in
        *" --settings "* | *" --settings="* | *" -s "*) ;;
        *) MAVEN_ARGS="${MAVEN_ARGS:+$MAVEN_ARGS }--settings $XDG_CONFIG_HOME/maven/settings.xml" ;;
    esac
fi

: "${DOCKER_CONFIG:=$XDG_CONFIG_HOME/docker}"

: "${DOTNET_CLI_HOME:=$XDG_DATA_HOME/dotnet}"
: "${DOTNET_BUNDLE_EXTRACT_BASE_DIR:=$XDG_CACHE_HOME/dotnet/bundle-extract}"
: "${NUGET_PACKAGES:=$XDG_CACHE_HOME/nuget/packages}"
: "${NUGET_HTTP_CACHE_PATH:=$XDG_CACHE_HOME/nuget/http-cache}"
: "${NUGET_PLUGINS_CACHE_PATH:=$XDG_CACHE_HOME/nuget/plugins-cache}"

export NPM_CONFIG_CACHE
export NPM_CONFIG_USERCONFIG
export NODE_REPL_HISTORY
export PNPM_HOME
export CARGO_HOME
export RUSTUP_HOME
export GOPATH
export GOMODCACHE
export GOCACHE
export GRADLE_USER_HOME
export _JAVA_OPTIONS
export MAVEN_ARGS
export DOCKER_CONFIG
export DOTNET_CLI_HOME
export DOTNET_BUNDLE_EXTRACT_BASE_DIR
export NUGET_PACKAGES
export NUGET_HTTP_CACHE_PATH
export NUGET_PLUGINS_CACHE_PATH

if [ -n "${JAVA_HOME-}" ]; then
    export JAVA_HOME
fi

# Keep selected tools already in the project prefix. Insert missing ones
# before the system paths, dropping inherited defaults when roots change.
toolchain_pending=":$HOME/.local/bin:$CARGO_HOME/bin:$GOPATH/bin:"
toolchain_pending="$toolchain_pending$PNPM_HOME/bin:$PNPM_HOME${JAVA_HOME:+:$JAVA_HOME/bin}:"
toolchain_owned="$toolchain_pending$XDG_DATA_HOME/cargo/bin:$XDG_DATA_HOME/go/bin:"
toolchain_owned="$toolchain_owned$XDG_DATA_HOME/pnpm/bin:$XDG_DATA_HOME/pnpm:/usr/lib/jvm/default/bin:"
toolchain_nvm_dir="${NVM_DIR:-$XDG_DATA_HOME/nvm}"
toolchain_remaining=${PATH:+$PATH:}
toolchain_path=
toolchain_separator=
while [ -n "$toolchain_remaining" ]; do
    toolchain_entry=${toolchain_remaining%%:*}
    toolchain_remaining=${toolchain_remaining#*:}
    case "$toolchain_entry" in
        "$toolchain_nvm_dir"/versions/node/*/bin | "$toolchain_nvm_dir"/versions/io.js/*/bin | \
        "$toolchain_nvm_dir"/bin | "$PI_CODING_AGENT_DIR/bin" | "$XDG_CONFIG_HOME/pi/agent/bin") continue ;;
    esac
    case "$toolchain_pending" in
        *":$toolchain_entry:"*)
            toolchain_pending=${toolchain_pending%%":$toolchain_entry:"*}:${toolchain_pending#*":$toolchain_entry:"}
            ;;
        *)
            case "$toolchain_owned" in
                *":$toolchain_entry:"*) continue ;;
            esac
            ;;
    esac
    case "$toolchain_entry" in
        /usr/local/sbin | /usr/local/bin | /usr/sbin | /usr/bin | /sbin | /bin)
            toolchain_entry="${toolchain_pending#:}$toolchain_entry"
            toolchain_pending=
            ;;
    esac
    toolchain_path="$toolchain_path$toolchain_separator$toolchain_entry"
    toolchain_separator=:
done
PATH="$toolchain_path$toolchain_separator${toolchain_pending#:}$PI_CODING_AGENT_DIR/bin"
export PATH
unset toolchain_owned toolchain_pending toolchain_nvm_dir toolchain_remaining
unset toolchain_path toolchain_separator toolchain_entry NVM_DIR NVM_BIN NVM_INC
