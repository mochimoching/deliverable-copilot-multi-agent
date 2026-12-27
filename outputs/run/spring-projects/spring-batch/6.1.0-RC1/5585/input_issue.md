# listener exceptions are skippable in scan mode but fatal elsewhere

**Issue番号**: #5585
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-10-12
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5585

## 内容

This came out of https://github.com/spring-projects/spring-batch/discussions/5578.

Listeners are not designed to throw exceptions. None of the listener methods declare one, and the reference documentation already says so `ChunkListener`: "Errors must be handled in the implementation or the step will terminate". This is how a fault-tolerant chunk-oriented step behaves: an exception thrown by a listener while reading, processing or writing a chunk fails the step.

There is one exception. When a chunk is scanned after a write failure, an exception thrown by a write listener is treated as a write failure of the item being scanned. The item is skipped and the step carries on. So the same listener bug is skippable during a scan but fatal on the first write of a chunk.

This also leads to inconsistent counts. An item whose `afterWrite` listener fails is counted as both written and skipped.

**Expected behavior**

The scan should stop skipping listener exceptions, so that they are fatal everywhere. The step should fail and remain restartable, as it does for any other listener failure. The Javadoc of `ItemReadListener`, `ItemProcessListener` and `ItemWriteListener`, and the reference documentation, should also state that listeners are not designed to throw. An exception thrown by a listener is never subject to skip or retry, and it terminates the step. Today only `ChunkListener` documents this.

**Note**

`StepListenerFailedException` is already deprecated for removal (since 6.0), because step listeners are not designed to throw exceptions. An exception in a listener should not be treated by the framework as a read/process/write failure (and hence subject to the retry/skip policy), but rather should be considered fatal. v5.x was inconsistent about this, and v6 fixed it (the scan is the only leftover).
