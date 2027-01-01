# LIMIT roadmap

## Preparing for 1.0

This development build uses 0.9.0 as the comparison baseline. See the [release checklist](docs/RELEASE-1.0.md) before distribution. **Protection center → Updates → Check on GitHub** checks stable release metadata on request. GitHub receives the network address. No files, configuration, installed version or login details are sent. LIMIT requires both the versioned EXE and its detached signature to be present before offering the release page. Use **Verify EXE** separately after downloading.

After a change of drive letter, choose **External backups → Locate original backup folder**. LIMIT checks volume and directory identity before persisting any replacement path. If the latest encrypted version survived an interruption but saving the receipt failed, LIMIT checks its contents against the same local version before resuming.

**Available in [0.9.0 pilot](CHANGELOG.md)**　Protect selected Windows folders, review alerts, keep encrypted versions and restore a copy to a separate folder. [Test notes](TESTS.md) distinguish automated checks from hands-on trials.

## Next checks

| Question | What will count as evidence |
| --- | --- |
| Can someone restore a copy on another PC? | Take an encrypted sample backup to a second Windows computer, recover into an empty folder and compare every restored file with its known original. Repeat with a wrong password and verify that nothing is written. |
| What if an external drive goes offline? | Interrupt a sample backup, reconnect the drive under another letter and verify that the previous complete version still opens. Check that the interface marks any incomplete copy. |
| Can a user recover from a canceled prompt? | Test Windows Hello on a physical device. Declining the prompt must leave existing folder protection unchanged. Check the instructions in all three languages. |

## Before wider rollout

Document upgrade and uninstall behavior for persistent NTFS rules. Repeat recovery drills after an upgrade. Publish the results, any limitations and the signing status with the matching download. Review the [security model](SECURITY.md) before testing. Test folder permissions and backup recovery separately.

## Help choose what comes next

These are proposed checks without fixed delivery dates. [Suggest a use case](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/issues/new?template=feature.yml) using synthetic details or [contribute a test](CONTRIBUTING.md). Send security concerns through the [private channel](SECURITY.md).
