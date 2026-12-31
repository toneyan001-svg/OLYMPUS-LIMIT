# Security of OLYMPUS LIMIT

This Windows pilot is intended for evaluation with test files. Keep a separate, offline backup of important data.

## Reporting a security concern

Use [GitHub private vulnerability reporting](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/security/advisories/new) when available. Include the version, Windows build, expected behaviour and an example with synthetic files. Do not post passwords, production databases, paths containing personal information or real customer documents.

## Trust boundaries

- Folder guards deny conflicting file opens on the same Windows machine. They apply after the process has acquired each file. They do not stop local administrators, terminate other processes, or keep a folder locked while Windows is signed out. Exiting LIMIT releases the handles.
- The current user's Windows profile, desktop and installation directory must be trusted. DPAPI stores selected folder paths and filesystem identities for that user. Other processes running as that user may also access those settings.
- The SQLCipher database and its backups require the owner's password. The application does not encrypt original Windows files or exported ZIP files in place.
- Desktop and sign-in modes use native controls with in-process operations. They do not start a web server. The explicit developer flag `--headless` starts an IPv4 loopback server without a desktop folder picker. Never expose it to a network.
- Quick rules are local to the signed-in Windows user. Anyone with access to that desktop can pause or remove them without a vault password. Pausing releases file handles for all programs. After five minutes, a scan tries to reacquire eligible files. Changes during the pause are not undone.
- Older password-controlled rules cannot be paused or removed via quick actions. Full exit still releases all open handles. Remembered rules are stored in folders.dpapi and checked against the recorded directory identity on restart.
- A folder rule is local to the Windows profile and installation data directory. Archive recovery on another machine does not transfer that rule. Verify every restored folder.
- The release executable is unsigned. Compare its SHA-256 with the release listing. A checksum alone does not establish a trusted publisher.
