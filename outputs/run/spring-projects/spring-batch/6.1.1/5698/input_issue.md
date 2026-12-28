# H2 migration script for v6.0 should carry the job sequence value over to BATCH_JOB_INSTANCE_SEQ

**Issue番号**: #5698
**状態**: closed | **作成者**: beyondwin | **作成日**: 2026-12-03
**ラベル**: in: core, type: enhancement, related-to: ddl-scripts, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5698

## 内容

**Bug description**

The H2 migration script for Spring Batch 6.0 creates the job instance sequence at 1. On a 5.2 database with a job instance at ID 1, creating the first new job instance after migration raises a duplicate primary key error (SQLState 23505). Each failed attempt consumes a sequence value, so with job instances 1 to N, the first N creations fail. The script was added in 2c30f147c for #4983. It contains the comment `-- Copy last value from old sequence to new sequence`, but no statement does the copy before `DROP SEQUENCE BATCH_JOB_SEQ`.

**Environment**

Spring Batch 5.2.6 H2 schema, 6.1.0 migration script (unchanged since 6.0.0), H2 2.5.252 (also with 2.4.240), Java 25.

**Steps to reproduce**

1. Initialize an H2 database with the Spring Batch 5.2.6 schema-h2.sql script.
2. Run the following statement:

       INSERT INTO BATCH_JOB_INSTANCE (JOB_INSTANCE_ID, VERSION, JOB_NAME, JOB_KEY)
       VALUES (NEXT VALUE FOR BATCH_JOB_SEQ, 0, 'oldJob', 'a');

3. Apply org/springframework/batch/core/migration/6.0/migration-h2.sql from the 6.1.0 core jar.
4. Run the following statement:

       INSERT INTO BATCH_JOB_INSTANCE (JOB_INSTANCE_ID, VERSION, JOB_NAME, JOB_KEY)
       VALUES (NEXT VALUE FOR BATCH_JOB_INSTANCE_SEQ, 0, 'newJob', 'b');

   The insert fails with `Unique index or primary key violation: "PUBLIC.CONSTRAINT_3 PRIMARY KEY ON PUBLIC.BATCH_JOB_INSTANCE(JOB_INSTANCE_ID) ( /* key:1 */ ...)"`.

**Expected behavior**

The insert succeeds with ID 2. The script currently creates the new sequence at 1, and H2 rejects the insert.

The PostgreSQL script, for example, renames the sequence and keeps its value. For DB2 LUW, which cannot rename a sequence, a comment in the script asks users to carry the last sequence number over to a new sequence (#5166). H2 cannot rename a sequence either, but it can start the new sequence from the next value of the old one in the same script.

**Minimal Complete Reproducible example**

The steps above are the complete example. The pull request adds a test to `H2MigrationScriptIntegrationTests` that fails without the fix.


## コメント

### コメント 1 by beyondwin (2026-12-03)

PR: #5699

### コメント 2 by fmbenhassine (2026-12-03)

Thank you for raising this!

> It contains the comment `-- Copy last value from old sequence to new sequence`, but no statement does the copy before `DROP SEQUENCE BATCH_JOB_SEQ`.

That comment was expected to be a manual action by the user, it should have had a "TODO: ...". But still, it reads ambiguous anyway, so the PR #5699 is welcome. I will plan it for the next release.

