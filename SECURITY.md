# Security of OLYMPUS LIMIT

This Windows pilot is intended for evaluation with test files. Keep a separate, offline backup of important data.

## Reporting a security concern

Use [GitHub private vulnerability reporting](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/security/advisories/new) when available. Include the version, Windows build, expected behaviour and an example with synthetic files. Do not post passwords, production databases, paths containing personal information or real customer documents.

## Trust boundaries

- Folder guards deny conflicting file opens on the same Windows machine. They apply after the process has acquired each file. They do not stop local administrators, terminate other processes, or keep a folder locked while Windows is signed out. Exiting LIMIT releases the handles.
- The current user's Windows profile, desktop and installation directory must be trusted. DPAPI stores selected folder paths and filesystem identities for that user. Other processes running as that user may also access those settings.
- The SQLCipher database and its backups require the owner's password. The application does not encrypt original Windows files or exported ZIP files in place.
- LIMIT listens only on IPv4 loopback for the UI. Do not expose that listener to the internet. The background launcher waits for the user to request the browser UI.
- A folder rule is local to the Windows profile and installation data directory. Archive recovery on another machine does not transfer that rule. Verify every restored folder.
- The release executable is unsigned. Compare its SHA-256 with the release listing. A checksum alone does not establish a trusted publisher.
