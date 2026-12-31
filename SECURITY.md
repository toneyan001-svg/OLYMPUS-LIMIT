# Security of OLYMPUS LIMIT

This Windows pilot is intended for evaluation with test files. Keep a separate, offline backup of important data.

## Reporting a security concern

Use [GitHub private vulnerability reporting](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/security/advisories/new) when available. Include the version, Windows build, expected behaviour and an example with synthetic files. Do not post passwords, production databases, paths containing personal information or real customer documents.

## Trust boundaries

- Folder guards deny conflicting file opens on the same Windows machine. They apply after the process has acquired each file. They do not stop local administrators, terminate other processes, or keep a folder locked while Windows is signed out. Exiting LIMIT releases the handles.
- The current user's Windows profile, desktop and installation directory must be trusted. DPAPI stores selected folder paths and filesystem identities for that user. Other processes running as that user may also access those settings.
- The SQLCipher database and its backups require the owner's password. The application does not encrypt original Windows files or exported ZIP files in place.
- Desktop and sign-in modes use native controls with in-process operations. They do not start a web server. The explicit developer flag `--headless` starts an IPv4 loopback server without a desktop folder picker. Never expose it to a network.
- Quick rules are local to the signed-in Windows user. By default, anyone with access to that desktop can pause or remove them. Optional owner approval requires a fresh password for weakening a rule, exporting or updating a recovery point, disabling sign-in startup and exiting through LIMIT. It does not prevent process termination, profile tampering or account compromise. Pausing releases file handles for all programs. After five minutes, a scan tries to reacquire eligible files. Changes during the pause are not undone.
- Older password-controlled rules cannot be paused or removed via quick actions. Full exit still releases all open handles. Remembered rules are stored in folders.dpapi and checked against the recorded directory identity on restart.
- A folder rule is local to the Windows profile and installation data directory. Archive recovery on another machine does not transfer that rule. Verify every restored folder.
- Smart mode intentionally allows writes. It observes file metadata and uses distinct-path thresholds. First writes, long-running handles, missed events and slow or metadata-preserving changes can escape detection. Detection is not attribution. Batch edits or comparing a stale checkpoint at startup may trigger false alerts. Check the actual lock and skip counts.
- Recovery files and checkpoints use [current-user DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata). They are separate from the SQLCipher vault and its backups. A process under the same user can access or destroy them. Moving the profile may make copies unreadable. Export before removal or migration. ZIP files contain plaintext file contents without NTFS permissions, streams or empty directories.
- The optional per-user Explorer command opens a preview. Approving a mode still requires the user to act in the desktop window. When login startup is on, LIMIT requests [Windows restart after a crash](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-registerapplicationrestart). Windows may require confirmation. Crashes and forced exits release locks.
- The release executable is unsigned. Compare its SHA-256 with the release listing. A checksum alone does not establish a trusted publisher.
