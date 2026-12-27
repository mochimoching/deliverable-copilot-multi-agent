*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 21:59:05に生成されました。*

# トランザクション同期に関するResourcelessTransactionManagerの動作をドキュメント化

## 課題概要

ステップのデフォルトのトランザクションマネージャーである `ResourcelessTransactionManager` について、トランザクション同期に関する動作がドキュメント化されました（[#5460](https://github.com/spring-projects/spring-batch/issues/5460)）。**変更はJavadocとリファレンスの追記だけで、実行時の動作は変わりません。** ただし、ステップ内でJPAを使い、別トランザクションで更新している処理では、古い値の読み取りや更新の消失が起こり得るため、見直しをお勧めします。

### 名前の印象と実際の動作の違い

「リソースレス」という名前からは、スレッドに何もバインドされないように見えます。しかし実際には、トランザクション同期が有効です。

| 観点 | 実際の動作 |
|---|---|
| リソースの管理 | 管理しない。コミットもロールバックも行わない |
| トランザクション同期 | 有効（`SYNCHRONIZATION_ALWAYS`） |
| JPAの `EntityManager` | チャンクまたはtaskletのトランザクションの間、スレッドにバインドされ、同じものが再利用される |

- **トランザクション同期**: トランザクションの完了などに合わせてコールバックを実行したり、リソースをスレッドにバインドしたりするSpringの仕組みです。同期が有効だと、ステップ内のJPAの読み取りは毎回同じ `EntityManager` を使います。
- **`SYNCHRONIZATION_ALWAYS` / `SYNCHRONIZATION_NEVER`**: `AbstractPlatformTransactionManager` の設定値で、同期を常に有効にするか、有効にしないかを表します。`ResourcelessTransactionManager` はこの設定をオーバーライドしていないため、デフォルトの `SYNCHRONIZATION_ALWAYS` になります。

### 更新が消失する流れ

issueでは、同じエンティティを読み、1減らして保存する処理を繰り返す例が挙げられています。このような「読み取り→変更→書き込み」の繰り返しを、read-modify-writeループと呼びます。書き込みは、独自の `EntityManager` を持つ別の `@Transactional` で行われます。別トランザクションにする設定の例としては、追加されたリファレンスに `REQUIRES_NEW` が挙げられています。これは、既存のトランザクションとは別に、新しいトランザクションを開始する伝播設定です。

次の図では、一次キャッシュの動作が前提になります。

- **一次キャッシュ（永続化コンテキスト）**: `EntityManager` が管理対象のエンティティを保持する領域です。管理対象のエンティティを再度クエリしても、保持しているインスタンスが返ります。

```plantuml
@startuml
participant "ステップ" as Step
participant "読み取り用\nEntityManager" as EM
participant "書き込み\n(別トランザクション)" as Writer
database "DB" as DB

note over Step, EM: チャンクまたはtasklet全体で\n同じEntityManagerを使用

== 1回目 ==
Step -> EM : 読み取り
EM -> DB : クエリ
DB --> EM : 15
EM --> Step : 15（以後キャッシュ）
Step -> Writer : 15 - 1 = 14 を保存
Writer -> DB : 14 をコミット

== 2回目 ==
Step -> EM : 再読み取り
EM -> DB : クエリ
DB --> EM : 14
EM --> Step : キャッシュ済みの 15
note right of EM: 管理対象のエンティティは\nクエリ結果で上書きされない
Step -> Writer : 15 - 1 = 14 を保存
Writer -> DB : 14 をコミット（本来は 13）
@enduml
```

何回繰り返しても書き込む値は14のままで、減算は1回分しか反映されません。例外も発生しないため、気付きにくい問題です。

- **更新の消失（lost update）**: 古い値をもとに書き込むことで、先に行われた更新が上書きされて失われる現象です。

## 原因

次の2つに分けられます。

1. **古い値が読み取られる原因**: `EntityManager` がチャンクまたはtasklet全体にわたって存続し、キャッシュ済みのエンティティを返すためです。これは永続化コンテキストのスコープに由来する動作で、`ResourcelessTransactionManager` に限らず、**どのトランザクションマネージャーでも起こります**。
2. **ドキュメント上の原因**: `ResourcelessTransactionManager` にJavadocがなく、同期を意図的に有効にしていることや、その注意点が利用者に伝わっていませんでした。

## 対応方針

### 同期の設定は変更しない

起票者は `SYNCHRONIZATION_NEVER` のほうが適切ではないかと質問しましたが、メンテナーは、Spring Batch自体が同期を必要としているため変更しないと回答しました。`SYNCHRONIZATION_NEVER` にすると、次の問題が起こることを確認したとしています。

- `TaskletStep` が `Transaction synchronization is not active` で失敗する
- `FlatFileItemWriter` が、ロールバックされたチャンクの行を保持したままになる

`FlatFileItemWriter` は、内部で使う `TransactionAwareBufferedWriter` を通じて同期を登録し、ロールバックされたチャンクの行を破棄します。マネージャー自体は何もロールバックしませんが、この破棄処理のために同期が必要です。

### ドキュメントの変更内容

コミット [b828a126eda8](https://github.com/spring-projects/spring-batch/commit/b828a126eda8e5b79545607ecdad528025337cbf) で、次の3ファイルが変更されました。

| ファイル | 変更内容 |
|---|---|
| `ResourcelessTransactionManager.java` | クラスのJavadocを新規追加。リソースを管理しないこと、同期が意図的に有効であること、`EntityManager` などがチャンクまたはtasklet全体で存続することを記載。コードの変更はなし |
| `database-tips-appendix.adoc` | JPAの節を新設し、別トランザクションで更新されたエンティティを読む際の注意点と回避策を記載 |
| `configuring.adoc` | 既存のNOTEに、デフォルトのマネージャーはコミットもロールバックもしないこと、DBなどに書き込む場合はそのリソースのトランザクションマネージャーを使うこと、上記の節への参照を追加 |

### 古い値の読み取りを避ける方法

リファレンスには、次の3つの方法が記載されています。「向いている場合」は、記載内容をもとに整理した目安です。

| 方法 | 向いている場合 | 効果 |
|---|---|---|
| 読み取りと書き込みを同じトランザクションで行う | 書き込みを別トランザクションに分ける必要がない | 同じ `EntityManager` から自身の更新が見える |
| 読み取りを独自の短いトランザクションで行う | 書き込みを別トランザクションのままにする必要がある | 読み取りのたびに新しい `EntityManager` から始まる |
| 再読み取りの前に `EntityManager#clear()` または `EntityManager#refresh(Object)` を呼ぶ | トランザクションの構成を変えず、読み取り側で対処したい | キャッシュを破棄、またはエンティティを最新化できる |

`JpaTransactionManager` に切り替えても、古い値の読み取りは解決しません。Javadocがこれを勧めているのは、DBへの書き込みをコミット・ロールバックの対象にするためです。

### 業務での確認ポイント

- この変更に伴うコードの修正は不要です。
- ステップ内でJPAを使う場合は、同じエンティティを読み直す処理と、`REQUIRES_NEW` などの別トランザクションでの更新が組み合わさっていないかを確認してください。該当する場合は、上記の回避策を検討します。
- DBに書き込むステップで、トランザクションマネージャーの指定を省略していないかを確認してください。デフォルトの `ResourcelessTransactionManager` は、DBの更新をコミットもロールバックもしません。そのため、チャンクが途中で失敗しても、書き込み済みの更新はこのマネージャーでは取り消されません。該当する場合は、JDBCなら `JdbcTransactionManager`、JPAなら `JpaTransactionManager` のように、書き込み先に対応するマネージャーを指定してください。
