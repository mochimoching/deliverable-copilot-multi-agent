*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:18:43に生成されました。*

# Jacksonの実行コンテキストシリアライザーが、自身でシリアライズした配列のデシリアライズに失敗する

## 課題概要

`ExecutionContext` に配列（`String[]` や `int[]` など）を入れたジョブが、**初回は正常に動くのに、再起動時に失敗する**というバグです（[#5636](https://github.com/spring-projects/spring-batch/issues/5636)）。

`JacksonExecutionContextStringSerializer` と `Jackson2ExecutionContextStringSerializer` は、配列をエラーなくシリアライズしますが、自分で書き込んだその配列をデシリアライズできません。

### 前提知識の補足

- **`ExecutionContext` の保存と読み戻し**: シリアライズして保存され、再起動時やステップ実行の再読み込み時に読み戻されます。
- **型ID**: JSON に埋め込まれる、元の Java クラスを示す情報です。デシリアライズ時に、どのクラスへ復元するかを決めるために使われます。
- **`PolymorphicTypeValidator`**: 型IDから復元してよいクラスを制限する、Jackson の安全策です。信頼できないデータから任意のクラスが生成されるのを防ぎます。
- **配列のクラス名**: Java 内部では、`String[]` は `[Ljava.lang.String;`、`int[]` は `[I` と、`[` で始まる名前で表されます。

### 問題が表面化する流れ

読み戻しが起きるまでエラーが出ないため、問題に気づくのが遅れます。

```plantuml
@startuml
participant "ジョブ" as Job
participant "シリアライザー\n(Jackson / Jackson2)" as Ser
database "保存先" as DB

== 初回実行 ==
Job -> Ser : 配列を含む ExecutionContext を serialize
Ser -> DB : 配列の型ID付きJSONを保存
note right of Ser : 配列でもエラーにならない

== 再起動時 ==
Job -> Ser : ExecutionContext の読み戻し
DB -> Ser : 保存済みJSON
Ser -> Ser : 型ID「[Ljava.lang.String;」の\n許可判定
Ser --> Job : 拒否されて例外
note right of Job : ここで初めて失敗が表面化
@enduml
```

### シリアライザーごとの違い

| シリアライザー | 対応する Jackson | 発生する例外 |
|---|---|---|
| `JacksonExecutionContextStringSerializer` | Jackson 3（`tools.jackson`） | `InvalidTypeIdException`（`PolymorphicTypeValidator` が解決を拒否） |
| `Jackson2ExecutionContextStringSerializer` | Jackson 2（`com.fasterxml.jackson`） | `JsonMappingException`（`... is not trusted`） |

## 原因

書き込み時は配列を受け入れる一方、**読み込み時の許可判定が配列型を考慮していない**ことが原因です。

- **`JacksonExecutionContextStringSerializer`**: `java.lang.` や `java.util.` などのプレフィックスで型を許可しています。配列の型IDは `[` で始まるためどれにも一致せず、`String` は許可されるのに `String[]` は拒否されます。
- **`Jackson2ExecutionContextStringSerializer`**: クラス名を固定のセットと照合しています。このセットに配列型が含まれていないため、拒否されます。

## 対応方針

すべての配列を許可するのではなく、**配列の要素の型がすでに信頼されている場合だけ許可**します。`allowIfSubTypeIsArray()` で配列を一律に許可する方法は、信頼する型の範囲が現在より広がるため、issue で避けるべきとされています。

### 変更内容（PR [#5637](https://github.com/spring-projects/spring-batch/issues/5637) の diff より）

どちらのクラスにも `isTrustedArrayType` メソッドが追加されました。多次元配列は最も内側の要素型までたどり、それがプリミティブ型か信頼済みの型であれば許可します。

- **`JacksonExecutionContextStringSerializer`**: 要素型がプリミティブ型か、許可済みのプレフィックスに一致する配列を読み戻せるようになりました（配列以外の型の許可範囲は変わりません）。
- **`Jackson2ExecutionContextStringSerializer`**: 要素型がプリミティブ型か、信頼済みセットに含まれるクラスの配列を読み戻せるようになりました。

### 修正前後の比較

次の型は、両シリアライザーのテストで修正後の動作が確認されています。

| 配列の型 | 修正前の読み戻し | 修正後の読み戻し | 理由 |
|---|---|---|---|
| `String[]`、`Long[]` | 失敗 | 成功 | 要素型が信頼済み |
| `int[]` | 失敗 | 成功 | 要素型がプリミティブ |
| `String[][]` | 失敗 | 成功 | 最も内側の要素型が信頼済み |
| `File[]` | 失敗 | **失敗（意図どおり）** | 要素型 `java.io.File` が信頼されていない |

`JacksonExecutionContextStringSerializer` が許可するプレフィックスは、`java.util.`、`java.sql.`、`java.lang.`、`java.math.`、`java.time.`、`java.net.`、`javax.xml.namespace.QName`、`org.springframework.batch.` です。一方、`Jackson2ExecutionContextStringSerializer` はプレフィックスではなくクラス名の固定セットで判定するため、許可される範囲が同じとは限りません。

### 業務への影響

- **確認すること**: 次の両方に当てはまるジョブが影響を受けます。
  1. `JobRepository` の設定で、`JacksonExecutionContextStringSerializer` か `Jackson2ExecutionContextStringSerializer` を指定している。
  2. `ExecutionContext` への `put` で、配列を渡している箇所がある。
- **該当した場合の対応**: 修正版（マイルストーンは 6.1.1）へ更新し、ジョブを途中で失敗させてから再起動するテストを実施してください。
- 信頼されない型の配列は、修正後も「保存は成功し、読み戻しで失敗する」ままです。独自クラスなどの配列を保存している場合は、`String[]` など信頼済みの型の配列に変換してから保存してください。修正版でも、再起動テストで読み戻せることを確認してください。
- 修正前に保存された配列入りの `ExecutionContext` も、修正版で読み戻せると推測されます。変更されたのは読み込み時の許可判定だけで、書き込み処理は変わっていないためです。ただし、直接確認するテストは diff にないので、本番の再起動前に検証環境で確認してください。

## バグの発生タイミング

- **バグの発生した Spring Batch のバージョン**: `main`（6.1.0-SNAPSHOT）、Java 25 で報告されています。
  - `for: backport-to-6.0.x` ラベルが付いているため、6.0.x 系にも影響すると推測されます。影響が始まったバージョンは、入力情報からは特定できません。
  - 修正対象のマイルストーンは 6.1.1 です。6.0.x 系へのバックポートが完了しているかは、入力情報からは確認できません。
- **バグが発生したコミット**: issue 本文と diff に記載がなく、特定できないためリンクは掲載していません。
