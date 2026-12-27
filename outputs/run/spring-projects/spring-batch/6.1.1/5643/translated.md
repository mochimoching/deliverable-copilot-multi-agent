*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:22:12に生成されました）*

# JacksonExecutionContextStringSerializerでZonedDateTimeとOffsetDateTimeの値のタイムゾーンが失われる

**Issue番号**: #5643
**状態**: closed | **作成者**: akshit-khandelwal47 | **作成日**: 2026-11-04
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5643

## 内容

**バグの説明**
デフォルトの`JacksonExecutionContextStringSerializer`を使用すると、実行コンテキストに保存された`ZonedDateTime`または`OffsetDateTime`は、UTCに変換されて戻ってきます。`2026-11-04T10:15:30+01:00[Europe/Paris]`は`2026-11-04T09:15:30Z`として、`2026-11-04T10:15:30+05:00`は`2026-11-04T05:15:30Z`として読み戻されます。時点(instant)は同じですが、ゾーンが失われているため、`equals()`は失敗し、`getHour()`や`toLocalDate()`などは、再起動後に、値を保存した実行時とは異なる結果を返します。

原因はJacksonの2つのデフォルト設定です。値はオフセットのみで書き込まれ(`"2026-11-04T10:15:30+01:00"`となるため、ゾーンの地域が欠落します)、読み込み時には`DateTimeFeature.ADJUST_DATES_TO_CONTEXT_TIME_ZONE`によってUTCに調整されます。

**環境**
Spring Batch 6.1.0-RC1および6.0.6、Jackson 3.0.4、Java 21。

**再現手順**
デフォルトのシリアライザーで、`ZonedDateTime`を保持するコンテキストをシリアライズし、デシリアライズします。

**期待される動作**
他の`java.time`の型(`LocalDate`、`LocalDateTime`、`Instant`)と同様に、読み戻された値が保存された値と等しくなること。

**最小限の完全な再現可能な例**
```java
JacksonExecutionContextStringSerializer serializer = new JacksonExecutionContextStringSerializer();
ZonedDateTime zonedDateTime = ZonedDateTime.of(2026, 11, 4, 10, 15, 30, 0, ZoneId.of("Europe/Paris"));
Map<String, Object> context = new HashMap<>(Map.of("zonedDateTime", zonedDateTime));

ByteArrayOutputStream out = new ByteArrayOutputStream();
serializer.serialize(context, out);
Map<String, Object> read = serializer.deserialize(new ByteArrayInputStream(out.toByteArray()));

assertEquals(zonedDateTime, read.get("zonedDateTime")); // fails: was 2026-11-04T09:15:30Z
```

デフォルト設定で`DateTimeFeature.WRITE_DATES_WITH_ZONE_ID`を有効にし、`DateTimeFeature.ADJUST_DATES_TO_CONTEXT_TIME_ZONE`を無効にすると、両方の値が修正されます。現在のバージョンですでに保存されているコンテキストも、元のオフセットのまま引き続き読み戻せます(ゾーンの地域は書き込まれていないため、復元できません)。この変更はテスト付きで用意してあり、PRを作成できます。(#5636 / [#5637](https://github.com/spring-projects/spring-batch/issues/5637) は同じクラスを配列に関して変更するもので、本件とは別です。)
