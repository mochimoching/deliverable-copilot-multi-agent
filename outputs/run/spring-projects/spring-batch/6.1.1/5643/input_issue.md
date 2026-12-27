# JacksonExecutionContextStringSerializer loses the time zone of ZonedDateTime and OffsetDateTime values

**Issue番号**: #5643
**状態**: closed | **作成者**: akshit-khandelwal47 | **作成日**: 2026-11-04
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5643

## 内容

**Bug description**
With the default `JacksonExecutionContextStringSerializer`, a `ZonedDateTime` or `OffsetDateTime` stored in the execution context comes back converted to UTC. `2026-11-04T10:15:30+01:00[Europe/Paris]` is read back as `2026-11-04T09:15:30Z`, and `2026-11-04T10:15:30+05:00` as `2026-11-04T05:15:30Z`. The instant is the same, but the zone is gone, so `equals()` fails and things like `getHour()` or `toLocalDate()` give different results after a restart than in the run that stored the value.

Two Jackson defaults cause it: the value is written with its offset only (`"2026-11-04T10:15:30+01:00"`, so the zone region is dropped), and on read `DateTimeFeature.ADJUST_DATES_TO_CONTEXT_TIME_ZONE` adjusts it to UTC.

**Environment**
Spring Batch 6.1.0-RC1 and 6.0.6, Jackson 3.0.4, Java 21.

**Steps to reproduce**
Serialize and deserialize a context holding a `ZonedDateTime` with the default serializer.

**Expected behavior**
The values read back are equal to the ones that were stored, like the other `java.time` types (`LocalDate`, `LocalDateTime`, `Instant`).

**Minimal Complete Reproducible example**
```java
JacksonExecutionContextStringSerializer serializer = new JacksonExecutionContextStringSerializer();
ZonedDateTime zonedDateTime = ZonedDateTime.of(2026, 11, 4, 10, 15, 30, 0, ZoneId.of("Europe/Paris"));
Map<String, Object> context = new HashMap<>(Map.of("zonedDateTime", zonedDateTime));

ByteArrayOutputStream out = new ByteArrayOutputStream();
serializer.serialize(context, out);
Map<String, Object> read = serializer.deserialize(new ByteArrayInputStream(out.toByteArray()));

assertEquals(zonedDateTime, read.get("zonedDateTime")); // fails: was 2026-11-04T09:15:30Z
```

Enabling `DateTimeFeature.WRITE_DATES_WITH_ZONE_ID` and disabling `DateTimeFeature.ADJUST_DATES_TO_CONTEXT_TIME_ZONE` in the default configuration fixes both values. Contexts already stored by the current version still read back, with their original offset (the zone region was never written, so it can't be recovered). I have that change with a test and can open a PR. (#5636 / #5637 change the same class for arrays; this is separate.)

