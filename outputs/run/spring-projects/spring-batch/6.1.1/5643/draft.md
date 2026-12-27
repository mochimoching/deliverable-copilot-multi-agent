## 課題概要

デフォルト設定の `JacksonExecutionContextStringSerializer` を使うと、実行コンテキストに保存した `ZonedDateTime` / `OffsetDateTime` が、**UTC に変換されて読み戻される**というバグです（[#5643](https://github.com/spring-projects/spring-batch/issues/5643)）。

**前提知識の補足**

- **`ExecutionContext`**: ジョブやステップの途中経過をキーと値で保持する入れ物です。メタデータとして永続化され、再起動時に読み戻されます。
- **`JacksonExecutionContextStringSerializer`**: `ExecutionContext` の内容を、Jackson で JSON 文字列に変換（シリアライズ）・復元（デシリアライズ）するクラスです。
- **`ZonedDateTime` と `OffsetDateTime`**: 前者は `Europe/Paris` のような地域（ゾーン ID）とオフセットを持ち、後者は `+05:00` のような UTC からのオフセットだけを持ちます。

保存した値と読み戻した値を比べると、次のようになります。

| 型 | 保存した値 | 修正前に読み戻した値 | 修正後に読み戻した値 |
|---|---|---|---|
| `ZonedDateTime` | `2026-11-04T10:15:30+01:00[Europe/Paris]` | `2026-11-04T09:15:30Z` | 保存した値と等しい |
| `OffsetDateTime` | `2026-11-04T10:15:30+05:00` | `2026-11-04T05:15:30Z` | 保存した値と等しい |

※「修正後」は、修正に含まれるテストの期待値に基づきます。

表している時点（instant）は同じですが、ゾーンの情報が失われるため、次の問題が起こります。

- 保存した値と読み戻した値を `equals()` で比較すると、等しくならない
- `getHour()` や `toLocalDate()` などの結果が、値を保存した実行時と再起動後で変わる

たとえば、コンテキストに保存した日時から処理対象日を求めたり、時刻で処理を分岐したりするバッチでは、再起動時だけ判定結果が変わるおそれがあります（影響を説明するための例で、issue に報告された事例ではありません）。

`ZonedDateTime` を保存してから再起動するまでの流れは次のとおりです。

```plantuml
@startuml
title 修正前: ZonedDateTime のゾーンが失われる流れ
participant "バッチ処理" as Batch
participant "JacksonExecutionContext\nStringSerializer" as Serializer
database "メタデータの保存先" as DB

== 初回実行 ==
Batch -> Serializer : 2026-11-04T10:15:30+01:00[Europe/Paris]
Serializer -> DB : "2026-11-04T10:15:30+01:00"
note right of Serializer : 書き込み時に地域\n(Europe/Paris) が欠落

== 再起動 ==
DB -> Serializer : "2026-11-04T10:15:30+01:00"
note right of Serializer : 読み込み時に\nUTC へ調整
Serializer -> Batch : 2026-11-04T09:15:30Z
note over Batch : 時点は同じだが、\nequals() や getHour() の結果が変わる
@enduml
```

## 原因

Jackson の日時に関する 2 つのデフォルト設定が、そのまま使われていたことが原因です。

| 段階 | デフォルトの動作 | 影響を受ける型 |
|---|---|---|
| 書き込み時 | オフセットだけを出力し、地域（`Europe/Paris` など）を書き込まない | `ZonedDateTime` |
| 読み込み時 | `DateTimeFeature.ADJUST_DATES_TO_CONTEXT_TIME_ZONE` により、値を UTC に調整する | `ZonedDateTime`、`OffsetDateTime` |

`ZonedDateTime` は両方の影響を受けます。`OffsetDateTime` はもともと地域を持たないため、問題になるのは読み込み時の調整です。

## 対応方針

[PR #5644](https://github.com/spring-projects/spring-batch/pull/5644) の diff では、`JacksonExecutionContextStringSerializer` の引数なしコンストラクタを変更し、内部で使う `JsonMapper.builder()` に次の 2 つの設定を加えています。

| 設定（`DateTimeFeature`） | 変更 | 効果 |
|---|---|---|
| `WRITE_DATES_WITH_ZONE_ID` | 有効化 | 書き込み時にゾーン ID も出力し、地域の欠落を防ぐ |
| `ADJUST_DATES_TO_CONTEXT_TIME_ZONE` | 無効化 | 読み込み時の UTC への調整をやめ、書き込まれたゾーンやオフセットを保つ |

```java
public JacksonExecutionContextStringSerializer() {
    this(JsonMapper.builder()
        .enable(DateTimeFeature.WRITE_DATES_WITH_ZONE_ID)
        .disable(DateTimeFeature.ADJUST_DATES_TO_CONTEXT_TIME_ZONE));
}
```

あわせて、`ZonedDateTime` と `OffsetDateTime` をシリアライズしてからデシリアライズし、元の値と等しいことを確認するテスト `testJavaTimeZonedAndOffsetDateTimeSerialization` が追加されています。

**利用者への影響と注意点**

- **デフォルト設定で使っている場合**: 修正を含むバージョンに上げれば、新たに保存する値はゾーンやオフセットを保ったまま読み戻せます。
- **独自の `JsonMapper.Builder` をコンストラクタに渡している場合**: 変更は引数なしコンストラクタに限られるため、上記の設定は自動では適用されません。同じ問題が起きないか、自分の設定を確認してください。
- **修正前に保存したデータがある場合**: issue 本文によると、修正後も元のオフセットのまま読み戻せます。ただし、地域は書き込まれていないため復元できません。なお、diff に旧形式のデータを読み込むテストは含まれていません。
- **UTC に変換される前提の回避コードがある場合**: 読み戻した値を元のゾーンに変換し直すなどの処理を入れていれば、アップグレード時に見直すとよいでしょう。

**issue 本文と diff の照合**: issue で提案された 2 つの設定変更と diff の内容は一致しており、齟齬はありません。

なお、[#5636](https://github.com/spring-projects/spring-batch/issues/5636) / [#5637](https://github.com/spring-projects/spring-batch/issues/5637) は同じクラスの配列に関する変更で、本件とは別です。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.1.0-RC1 および 6.0.6（報告者の環境。Jackson 3.0.4、Java 21）。最初に発生したバージョンは、入力情報からは特定できません。
- **バグが発生したコミット**: 入力情報に記載がなく、特定できないため、リンクは記載していません。
- **修正対象のバージョン**: マイルストーンは 6.1.1 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x 系への反映状況は入力情報からは確認できません。
