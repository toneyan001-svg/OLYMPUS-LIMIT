# Security of OLYMPUS LIMIT

This Windows pilot is intended for evaluation with test files. Keep a separate, offline backup of important data.

## Reporting a security concern

Use [GitHub private vulnerability reporting](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/security/advisories/new) when available. Include the version, Windows build, expected behaviour and an example with synthetic files. Do not post passwords, production databases, paths containing personal information or real customer documents.

## Automatic version history

- Backups are local, limited to explicitly selected desktop rules, and stop when LIMIT stops. Smart rules enable automatic copies by default. A separate opt-in enables them for read-only or NTFS rules. The SQLCipher vault backup excludes the history database.
- Folder names, timestamps, checksums and file contents are protected with [Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata). The SQLite container still exposes opaque IDs, record ordering, counts and sizes. A process with the same Windows identity can access or destroy backups. Use a separate offline backup for disaster recovery.
- Each version is bound to its rule and a random version ID. LIMIT verifies the decrypted ZIP, digest, entry names, count, lengths and checksums before extraction. Restore creates a fresh directory and writes new files only. Restored data and exported ZIPs are plaintext. Interrupted restoration can leave partially written output. Deletion is not a secure erase.
- The first retained version is excluded from automatic rotation. A capacity or verification failure aborts the transaction. Removing a rule stops future backups without clearing version history. The user can explicitly remove individual versions. Alerts suspend new automatic captures but slow or missed changes can still enter history. Verify files before trusting a version.

## Persistent NTFS mode

- This opt-in setting adds one explicit deny ACE to a verified personal folder. It targets the current user's SID with object and container inheritance. The mask covers file write and append, write attributes and extended attributes, deletion, creating child objects and deleting children. Reading, changing permissions, ownership and other accounts' access are untouched. See [Windows file access rights](https://learn.microsoft.com/en-us/windows/win32/fileio/file-security-and-access-rights) and [Windows permission inheritance](https://learn.microsoft.com/en-us/windows/win32/secauthz/automatic-propagation-of-inheritable-aces).
- Eligibility requires a local NTFS folder, its verified identity and owner, ordinary permissions and a complete bounded scan. Explicit child permissions, links and busy files can prevent activation. The app checks the resulting deny entry on every scanned object. Changes to ACLs are not atomic across an entire tree. Do not use shared or actively changing trees. Windows can normalize inheritance flags during propagation.
- The encrypted local rule file stores the original root DACL and an operation state before modification. Removal checks the account and directory identity and removes only the matching explicit deny from the live DACL. A pending or incomplete operation stays visible for review. Keep the profile until removal is verified. Older releases do not understand the NTFS rule format.
- The restriction persists after process exit. It does not revoke existing handles, prevent reading or copying, stop a different account or prevent the owner or an administrator from changing ACLs. Parent permissions can allow the root itself to be renamed. Owner approval is a UI control. It cannot enforce a password on Windows permission changes. Retain independent backups.

## Trust boundaries

- In-process folder guards deny conflicting file opens on the same Windows machine. They apply after the process has acquired each file. They do not stop local administrators, terminate other processes, or keep a folder locked while Windows is signed out. Exiting LIMIT releases the handles.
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
