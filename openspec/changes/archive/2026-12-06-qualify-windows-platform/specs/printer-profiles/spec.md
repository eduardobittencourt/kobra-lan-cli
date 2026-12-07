# Spec Delta

## MODIFIED Requirements

### Requirement: Private crash-safe profile management
Profile storage SHALL use private user-owned paths, reject unsafe names and symlinks, prevent replacement, serialize mutations, and preserve shared or active files on removal. On macOS, traversal SHALL allow only verified root-owned `/var` and `/tmp` aliases. On Windows, storage SHALL default under `Path.home()`, reject symlinks and NTFS reparse points, enforce protected owner DACLs, serialize mutations with OS locks, and store POSIX-style `owned_files` paths.

#### Scenario: Unsafe destination or concurrent writers
- **WHEN** a profile name escapes its storage root, a destination is a symlink or two writers contend for the same name
- **THEN** invalid operations fail before provisioning and only one complete profile can become registered without replacing existing data

#### Scenario: Interrupted removal or shared files
- **WHEN** deletion encounters shared PEMs, uncertain ownership, an active profile user or a filesystem failure
- **THEN** shared/uncertain material and active access are preserved, the command reports the outcome, and no partial state silently selects another target

#### Scenario: macOS root system alias under temporary or system paths
- **WHEN** profile or state operations on macOS target a path prefixed by the OS-owned `/var` or `/tmp` root alias (such as `$TMPDIR` under `/var/folders/...`) with no user-controlled symlinks below it
- **THEN** directory traversal resolves only that verified root-owned system alias to `/private/var` or `/private/tmp`, enforces strict non-symlink (`O_NOFOLLOW`) traversal on every remaining component, and enforces user ownership and `0700`/`0600` permissions on the managed target directories and files

#### Scenario: User-controlled symlink below macOS system alias
- **WHEN** a managed profile root, device state directory, or target file under `/var` or `/tmp` on macOS contains a user-controlled symlink
- **THEN** traversal rejects the path without following the symlink and without mutating files

#### Scenario: Windows private storage enforces protected DACLs and rejects reparse points
- **WHEN** profile or state operations on Windows create or access managed directories and files, or encounter a symlink, NTFS directory junction, or overly permissive DACL (for example granting access to `Users`, `Everyone`, or `Authenticated Users`)
- **THEN** created managed directories and files receive protected current-user/token-owner DACLs, reparse points and permissive ACLs are rejected safely without following targets or mutating managed data, and `owned_files` records canonical forward-slash relative paths

#### Scenario: Windows concurrent registry and device locks serialize mutations
- **WHEN** two processes or callers on Windows concurrently acquire a profile registry lock or per-device mutation lock (`.device.lock`)
- **THEN** non-blocking OS locks serialize exclusive writers against readers and other writers, failing safely without duplicating network operations or corrupting local state
