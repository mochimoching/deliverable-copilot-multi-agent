# Missing GraalVM runtime hints for MongoDB persistence model classes and resources

**Issue番号**: #5435
**状態**: closed | **作成者**: joshlong | **作成日**: 2026-06-21
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5435

## 内容

hi graalvm native image compilation fails in a new boot 4.1 + mognodb configuration 

if I create a `RuntimeHintsRegistrar` as follows it seems to work 

```
    static class Hints implements RuntimeHintsRegistrar {

        @Override
        public void registerHints(@NonNull RuntimeHints hints, @Nullable ClassLoader classLoader) {
            for (var c : new Class[]{
                    org.springframework.batch.core.repository.persistence.JobInstance.class,
                    org.springframework.batch.core.repository.persistence.ExecutionContext.class,
                    org.springframework.batch.core.repository.persistence.ExitStatus.class,
                    org.springframework.batch.core.repository.persistence.StepExecution.class,
                    org.springframework.batch.core.repository.persistence.JobExecution.class,
                    org.springframework.batch.core.repository.persistence.JobParameter.class,
            }) {
                hints.reflection().registerType(c, MemberCategory.values());
            }

            var prefix = "org/springframework/batch/core/";
            for (var r : new String[]{
                    "schema-mongodb", //
                    "schema-drop-mongodb"}) {
                for (var suffix : "jsonl,js".split(",")) {
                    var path = prefix + r + "." + suffix;
                    var resource = new ClassPathResource(path);
                    if (resource.exists()) {
                        hints.resources().registerResource(resource);
                    }
                }
            }
        }
    }
```

## コメント

### コメント 1 by DragonFSKY (2026-06-23)

Thanks for the report. I’d like to take a look if you think this is suitable for a community contribution.

My current idea is to keep the change limited to `CoreRuntimeHints`: register the MongoDB schema resources mentioned in the issue (`schema-mongodb` and `schema-drop-mongodb`, for both `jsonl` and `js`), and add reflection hints for the MongoDB persistence model classes listed there.

I’d also add a focused regression test that verifies those resources are available on the classpath and that the corresponding runtime hints are registered.

### コメント 2 by DragonFSKY (2026-06-23)

I opened #5441 with the focused change described above.
