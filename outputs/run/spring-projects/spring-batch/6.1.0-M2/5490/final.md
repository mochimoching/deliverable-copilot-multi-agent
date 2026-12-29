*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:59:33に生成されました。*

# ChunkOrientedStepがFaultTolerantChunkProcessorと異なり、チャンクスキャン中にItemProcessorを再呼び出ししない

## 課題概要

フォールトトレラントなステップで書き込みに失敗すると、アイテムを1件ずつ書き込み直すチャンクスキャンが行われます。このとき `ChunkOrientedStep` は `ItemProcessor` を再度呼び出さず、キャッシュ済みの処理結果をそのまま書き込みます。その結果、`SkipListener#onSkipInWrite` に、本来のスキップ理由であるビジネス例外ではなく、再書き込みで発生した別の例外が渡ることがあります。

**用語の補足**

- **チャンクスキャン**: チャンクの書き込みに失敗したとき、アイテムを1件ずつ書き込み直して、問題のあるアイテムを特定する動作です。
- **`TaskletStep` と `ChunkOrientedStep`**: どちらもチャンク処理に使われるステップ実装で、6.0.4には両方が含まれています。前者のコードパスは非推奨で、後者が新しい実装です。ビルダーでは、`.chunk(1, transactionManager)` と書くと前者、`.chunk(1).transactionManager(transactionManager)` と書くと後者になります。
- **`processorTransactional`**: スキャン時に `ItemProcessor` を再度呼び出すか、キャッシュ済みの処理結果を使い回すかを決めるフラグです。`true`（以前のデフォルト）なら再度呼び出し、`false` なら使い回します。
- **デタッチ状態と `@Version`**: デタッチ状態とは、JPAエンティティが永続化コンテキストの管理から外れた状態です。`@Version` は楽観ロック用のバージョン番号を保持するフィールドに付けます。

**新旧の動作の違い（6.0.4、報告の再現ケース）**

| 観点 | `TaskletStep`（非推奨） | `ChunkOrientedStep`（新） |
|---|---|---|
| スキャン中の `ItemProcessor` | 再度呼び出す | 呼び出さない |
| スキャンで書き込む対象 | 再処理で作成した新しい出力 | 失敗した書き込みで使ったキャッシュ済みの出力 |
| `onSkipInWrite` が受け取る例外 | `BusinessValidationException` | Hibernateの `PropertyValueException` |
| `processorTransactional` 相当の設定 | あり（デフォルトは `true`） | なし |

**再現条件**

報告では、次の条件を組み合わせ、有効 / 無効 / 有効の順にアイテムを入力しています。

- `ItemProcessor` が、生成されるidと `@Version` を持つJPAエンティティを作成する
- `ItemWriter` が `EntityManager.persist` と `flush` を呼び出す
- 無効なエンティティでは、`@PrePersist` コールバックが `BusinessValidationException` をスローする
- ステップで `BusinessValidationException` をスキップ対象にしている

環境はSpring Batch 6.0.4、Spring Boot 4.1.0、Hibernate ORM 7.4.1.Final、Java 17、H2です。報告者が[再現プログラム](https://github.com/se-meiser/spring-batch-scan-mode-reproducer)を公開しています。

**業務への影響**

確認が必要なのは、`ChunkOrientedStep`（`.chunk(1).transactionManager(...)` の形で構築したステップ）でフォールトトレラント機能を使い、書き込み失敗時に状態が変わるオブジェクトを `ItemProcessor` が返している場合です。該当する場合、修正版を適用するまでは、`onSkipInWrite` に渡る例外が本来の原因とは限らない前提でスキップ記録を読んでください。

- 無効なアイテムのスキップ自体は行われますが、報告される理由が誤っています。`SkipListener` でスキップ理由をログやテーブルに記録している場合、原因調査を誤らせるおそれがあります。
- JPAに限らず、書き込みの失敗によって出力オブジェクトの状態が変わる処理であれば、同様の問題が起こりえます。
- 報告者によると、Spring Batch 6の移行ガイドには、この動作変更も `processorTransactional` の代替手段も記載されていません。旧APIから移行する際は、ビルダーの構文だけでなく、スキップ時の動作も確認しておくと安全です。

## 原因

`ChunkOrientedStep` が、スキャン時に処理済みの出力を使い回すことが原因です。報告者の分析では、次の順に問題が起こります。

1. `ItemProcessor` がJPAエンティティを作成し、`ItemWriter` が `persist` と `flush` を呼び出します。
2. Hibernateがエンティティにidを割り当てた後、`@PrePersist` が `BusinessValidationException` をスローします。
3. トランザクションはロールバックされますが、Javaインスタンスに設定されたidは元に戻りません。エンティティは「idはあるが `@Version` はnull」という状態で残ります。
4. `ChunkOrientedStep#writeChunk` が、処理済みの出力を `chunkTracker.enterScanMode(chunk)` で保存します。
5. 続くトランザクションで、`ChunkOrientedStep#scan` がその出力を `itemWriter.write(singleItemChunk)` に直接渡します。
6. Hibernateは、idが設定済みのためこのエンティティをデタッチ状態とみなしますが、`@Version` がnullで矛盾するため `PropertyValueException` をスローします。この例外が `SkipListener#onSkipInWrite` に渡され、元の検証エラーが隠れます。

```plantuml
@startuml
participant ChunkOrientedStep as Step
participant ItemProcessor as Processor
participant ItemWriter as Writer
participant Hibernate
participant SkipListener as Listener

== 通常の書き込み ==
Step -> Processor : process(item)
Processor --> Step : 新しいエンティティ
Step -> Writer : write(chunk)
Writer -> Hibernate : persist / flush
Hibernate -> Hibernate : idを割り当て
Hibernate --> Writer : BusinessValidationException\n(@PrePersistで発生)
Writer --> Step : 例外
Step -> Step : ロールバック\n(エンティティのidは残る)
Step -> Step : 処理済みの出力を保存

== チャンクスキャン（別トランザクション） ==
note over Step, Processor : ItemProcessorは再度呼び出されない
Step -> Writer : write(保存済みの出力1件)
Writer -> Hibernate : persist / flush
Hibernate --> Writer : PropertyValueException
Writer --> Step : 例外
Step -> Listener : onSkipInWrite(PropertyValueException)
note over Listener : 本来の例外が渡らない
@enduml
```

一方、以前の `FaultTolerantChunkProcessor#transform` は、`processorTransactional` がfalseでない限り、スキャン時に入力アイテムを再処理していました。毎回新しいエンティティが作られるため、本来のビジネス例外がリスナーに渡ります。

なお、報告者は、6.0.4に含まれる次の修正とは別の問題だと説明しています。

- [#5210](https://github.com/spring-projects/spring-batch/issues/5210): スキャン前のロールバックと永続化コンテキストのクリーンアップに関する修正です。今回の古い状態はJavaオブジェクト自体に残るため、永続化コンテキストをクリアしても解消しません。
- [#5377](https://github.com/spring-projects/spring-batch/issues/5377): JPAのスキップ処理で `UnexpectedRollbackException` が発生する問題の修正です。今回はスキップ自体はされ、報告される理由だけが誤っています。

## 対応方針

メンテナーはこの報告を妥当な課題と認め、2026-08-25のコメントで次の方針を示しています。

- スキャン対象のアイテムに対して `ItemProcessor` を再度呼び出す、以前のデフォルト動作を復元する
- 新しい実装に `processorTransactional` フラグを再導入する

これは、報告者が挙げた3案のうち、案1（再呼び出しの復元）と案2（明示的なオプションの再導入）に相当します。

**修正コードについて**

紐づけられている [PR [#260](https://github.com/spring-projects/spring-batch/issues/260)](https://github.com/spring-projects/spring-batch/pull/260) は、`FlowParser` と `JsrJobOperator` を対象としたJSR-352（Javaの標準バッチ仕様）関連の変更で、`ChunkOrientedStep` や `processorTransactional` の変更を含みません。本件とは別の変更が誤って紐づいた可能性が高いと推測されます。本件の実際の修正コードや、再導入されるフラグの新しいビルダーでの指定方法とデフォルト値は確認できていません。

**利用者が注意したい点（方針からの推測）**

再呼び出しが復元されると、書き込み失敗時に、同じアイテムに対して `ItemProcessor` が複数回呼ばれることになります。外部APIの呼び出しや件数のカウントなどの副作用がある場合は、複数回実行されても問題ないかを確認しておくとよいでしょう。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0.4（報告および再現が確認されたバージョン）。それより前のバージョンへの影響は、入力からは確認できません。
- **バグが発生したコミット**: 入力に情報がなく、特定できません。そのため、リンクは記載していません。
- **修正の対象バージョン**: マイルストーンは6.1.0-M2です。`for: backport-to-6.0.x` ラベルも付いていますが、バックポートの完了状況は確認できません。
