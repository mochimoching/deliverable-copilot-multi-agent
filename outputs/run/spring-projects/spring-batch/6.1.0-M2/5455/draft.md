## 課題概要

Spring Batch 6.0.4で、プリミティブ型（`long`など）を型に指定したジョブパラメータは、**DBに保存できるのに読み戻せない**というバグです。読み取り時に`ClassNotFoundException: long`が発生し、前回のジョブ実行を取得できなくなります。

- 対象Issue: [#5455](https://github.com/spring-projects/spring-batch/issues/5455)
- ラベル: `type: bug`、`in: core`、`for: backport-to-6.0.x`
- マイルストーン: 6.1.0-M2

### 発生条件

報告されたのは、Kotlinで次のようにジョブパラメータを組み立てたケースです。

```kotlin
JobParametersBuilder()
    .addJobParameter(
        "timestamp",
        System.currentTimeMillis(),
        Long::class.java
    )
    .toJobParameters()
```

デバッグ時の`JobParameter`は`type=long`と表示されており、ラッパー型の`java.lang.Long`ではなく、プリミティブ型の`long`が型として渡っています。

> **補足: `long`と`java.lang.Long`の違い**
> `long`はプリミティブ型、`java.lang.Long`はそれをオブジェクトとして扱うためのラッパークラスです。`Class`オブジェクトも別物で、`getName()`の結果はそれぞれ`long`と`java.lang.Long`になります。

その結果、`BATCH_JOB_EXECUTION_PARAMS`テーブルには次のような行が保存されます。このテーブルはジョブ実行ごとのパラメータを保持し、`PARAMETER_TYPE`列の型名は、読み取り時に値を元の型へ戻すために使われます。

| JOB_EXECUTION_ID | PARAMETER_NAME | PARAMETER_TYPE | PARAMETER_VALUE |
|---|---|---|---|
| 60647 | timestamp | long | 1783593900136 |

### 保存から読み取り失敗までの流れ

```plantuml
@startuml
participant "アプリケーション" as App
participant "JobRepository" as Repo
participant "JdbcJobExecutionDao" as Dao
database "BATCH_JOB_EXECUTION_PARAMS" as DB

== ジョブ起動時（保存） ==
App -> Repo : type=long のパラメータでジョブを実行
Repo -> Dao : ジョブ実行を保存
Dao -> DB : PARAMETER_TYPE = "long" を書き込む
note right of Dao : 保存は成功する

== 前回のジョブ実行の参照時（読み取り） ==
App -> Repo : getLastJobExecution(...)
Repo -> Dao : getJobParameters(...)
Dao -> DB : パラメータを検索
DB --> Dao : PARAMETER_TYPE = "long"
Dao -> Dao : Class.forName("long")
Dao --> App : RuntimeException\n(ClassNotFoundException: long)
@enduml
```

### 業務への影響

- `JobRepository#getLastJobExecution(...)`などで最新のジョブ実行を参照すると失敗します。報告者のアプリケーションは起動時にこれを参照するため、**起動自体が失敗**しています。
- 古いバージョンから引き継いだメタデータに限った問題ではありません。失敗した行は、Spring Batch 6.0.4自体が書き込んだものです。
- 自分の環境が該当しそうかは、`PARAMETER_TYPE`列に`long`や`int`などのプリミティブ型名が入っていないかを見ると判断しやすいでしょう。

## 原因

型名の**保存方法と読み取り方法が対応していない**ことが原因です。

- **保存側**: `JdbcJobExecutionDao`の`insertParameter`が、型を`type.getName()`で文字列にして保存します。`long.class`の場合は`"long"`になります（この内容はIssueのコメントでの指摘によるもので、diffに保存側のコードは含まれていません）。
- **読み取り側**: `JdbcJobExecutionDao`の`getJobParameters`が、保存された文字列を`Class.forName(...)`で`Class`に戻します。`Class.forName(...)`はプリミティブ型の名前を解決できないため、`ClassNotFoundException`が発生し、`RuntimeException`に包まれてスローされます。

| パラメータの型 | 保存される`PARAMETER_TYPE` | `Class.forName(...)`での読み取り |
|---|---|---|
| `java.lang.Long` | `java.lang.Long` | 成功 |
| `long` | `long` | `ClassNotFoundException` |

## 対応方針

[PR #5456](https://github.com/spring-projects/spring-batch/pull/5456)で、型名の解決を`Class.forName(...)`からSpring Frameworkの`ClassUtils.forName(..., null)`に置き換えています。`ClassUtils.forName`は、通常のクラス名に加えて`long`、`int`、`boolean`などのプリミティブ型名も解決できるユーティリティです。

```java
// 修正前
parameterType = Class.forName(rs.getString("PARAMETER_TYPE"));
// 修正後
parameterType = ClassUtils.forName(rs.getString("PARAMETER_TYPE"), null);
```

### 修正箇所

報告された`JdbcJobExecutionDao`だけでなく、型名の文字列から`Class`を復元している他の4クラスにも同じ置き換えを行っています。

| クラス | 修正箇所 | 型名の読み取り元 |
|---|---|---|
| `JdbcJobExecutionDao` | `getJobParameters` | `PARAMETER_TYPE`列（Issueで報告された箇所） |
| `DefaultJobParametersConverter` | `parseType` | 文字列表現のジョブパラメータ |
| `JsonJobParametersConverter` | `decode` | JSON表現のジョブパラメータ |
| `Jackson2ExecutionContextStringSerializer` | `JobParameter`の`deserialize` | JSON内の`JobParameter`の型 |
| `JobParameterConverter` | `toJobParameter` | 永続化用`JobParameter`の型 |

テストでは、`JsonJobParametersConverterTests`に`testDecodePrimitiveType`が追加され、`"type":"long"`のJSONを`long.class`として復元できることを確認しています。

### 保存形式と既存データへの影響

Issueでは次の2案が示されていました。diffは読み取り側だけを変更しているため、**選択肢2に当たる修正**です。

| 案 | 内容 | 採否 |
|---|---|---|
| 選択肢1 | `java.lang.Long`のような完全修飾型名で保存する | 不採用 |
| 選択肢2 | `long`のまま保存し、読み取り側でプリミティブ型名を正しく扱う | 採用 |

保存形式は変わらないため、すでに`PARAMETER_TYPE = long`で保存された行も、修正版では型を解決でき、データの書き換えは不要と考えられます（diffの内容からの推測で、Issueに明記された説明ではありません）。

### 提供バージョン

- マイルストーンは6.1.0-M2です。
- 6.0.x系については、メンテナーが2026-08-26のコメントで、今後リリースされるv6.0.6で利用可能になると回答しています。

### Issue本文とdiffの差異

根本原因と修正の方向性に矛盾はありませんが、次の点で範囲が異なります。

- **修正範囲**: Issueで報告されたのは`JdbcJobExecutionDao`のみですが、diffでは上記の5クラスを修正しています。
- **テスト範囲**: Issueのコメントでは、プリミティブ型パラメータの保存と読み取りを往復で検証する回帰テストが提案されていました。diffで追加されたのはJSON変換のテストのみで、JDBC経由の往復テストは含まれていません。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0.4（報告されたバージョン。他のバージョンが影響を受けるかは、入力情報からは特定できません）
- **バグが発生したコミット**: Issueとdiffにはバグが混入したコミットの記載がなく、特定できないため、リンクは記載していません
