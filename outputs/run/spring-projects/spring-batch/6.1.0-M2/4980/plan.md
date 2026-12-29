## 1. 要件の要約

- Issue #4980「MongoDBジョブリポジトリにカスタムコレクションプレフィックスのサポートを追加」と PR #5031 の diff を統合し、業務経験2〜3年の Spring Batch 利用者向けに日本語で要約する。
- 構成は「課題概要／原因／対応方針」とする。ラベルが `type: feature` の機能追加なので、「バグの発生タイミング」は設けない。
- 自分のバッチへの効果(複数アプリの共存、環境分離)と、アップグレード時の注意点が伝わる内容にする。

## 2. 前提と未確認点

**前提**
- 事実の根拠は `translated.md` と `input_diff.txt` に限る。実行契約はガイドラインの出力先、ファイル名、パラメータの記述より優先する。
- 既定値は `BATCH_` なので、プレフィックスを指定しない標準構成ではコレクション名は変わらない。

**未確認点(記事で断定しないこと)**
- **diff は50000文字で切り詰められている。** `MongoJobRepositoryFactoryBean#createExecutionContextDao()` の途中で終わり、以降は見えない。次の点は確認できない。
  - 同クラスの残り(未設定時のインクリメンターの既定値の扱いなど)
  - テスト、ドキュメント、スキーマ用スクリプトの変更の有無
- **コレクションとシーケンスの初期データを誰が作るか。** 見える範囲に、カスタムプレフィックス用の自動作成処理はない。`MongoSequenceIncrementer` の `findOneAndUpdate` にも upsert 指定は見えない。事前準備が必要と考えられるが、手順は入力に書かれていない。
- **既存データの移行。** プレフィックス変更時に既存コレクションを移す処理は、見える範囲にない。
- **文字種や空文字の制約。** 確認できる検証は null 不可だけである。
- **`collectionPrefix` 属性の `@since`。** アノテーション側には記載がない。`getCollectionPrefix()` と `AbstractMongoBatchMetadataDao` は `@since 6.1` である。
- **AI明示の行と `#` 参照のリンク化を writer が行うか。** この依頼文には扱いの詳細がないため、writer 側の実行契約に従う。

## 3. 影響範囲

**記事作成で使うファイル**
- 入力: `translated.md`(主)、`input_diff.txt`(主)、`input_issue.md`(訳の確認用)
- 出力: writer 側の実行契約が指定する先。この計画では作成しない。

**記事で扱う変更対象(diff で確認できたもの)**

| 分類 | クラス | 変更の要点 |
|---|---|---|
| 設定(アノテーション) | `EnableMongoJobRepository`、`BatchRegistrar` | `collectionPrefix` 属性を追加し、ファクトリへ渡す |
| 設定(クラス継承) | `MongoDefaultBatchConfiguration` | オーバーライド可能な `getCollectionPrefix()` を追加 |
| ファクトリ | `MongoJobRepositoryFactoryBean`、`MongoJobExplorerFactoryBean`(6.0で非推奨) | `setCollectionPrefix()` を追加し、各DAOへ伝える |
| 共通基底(新規) | `AbstractMongoBatchMetadataDao` | 既定値 `BATCH_` とプレフィックスを保持 |
| DAO | `MongoJobInstanceDao`、`MongoJobExecutionDao`、`MongoStepExecutionDao`、`MongoExecutionContextDao` | 固定のコレクション名を「プレフィックス＋基本名」に変更 |
| 採番 | `MongoSequenceIncrementer` | コレクション名とシーケンス名の両方にプレフィックスを付与 |

## 4. 実装手順

1. **入力を読み、事実を整理する。** issue 由来、diff 由来、未確認に分ける。
2. **冒頭を書く。** AI明示は writer 側の実行契約に従う。
3. **課題概要を書く。**
   - MongoDB版ではコレクション名のプレフィックスを指定できず、JDBC版の `EnableJdbcJobRepository` には `tablePrefix` があるという差を示す。
   - issue が挙げる利点は、複数アプリのサポート、環境の分離、コレクション管理の容易化の3点。同じデータベースを共有する場面を例に説明する。
   - 回避策は `MongoJobRepositoryFactoryBean` といくつかのDAOの変更だった、と添える。
   - 用語の補足は各1〜2文とする。対象は、ジョブリポジトリのメタデータ、MongoDBのコレクション(RDBのテーブルに相当)、シーケンス用コレクションによる採番。
4. **原因を書く。** 不具合ではなく機能の不足として書く。diff の変更前コードを根拠に、`BATCH_JOB_INSTANCE` などの名前がDAOの定数に、`BATCH_SEQUENCES` が `MongoSequenceIncrementer` に固定されていたことを示す。
5. **対応方針を書く。** 次の順とする。
   - 利用者から見た指定方法: アノテーション属性、`getCollectionPrefix()` のオーバーライド、ファクトリの setter
   - 内部の仕組み: 新しい基底クラスと、DAOおよび採番への伝播
   - 独自インクリメンターの扱い: DAOに明示的に設定した場合、後からプレフィックスを変えても置き換えられない
   - アップグレード時の注意: `MongoSequenceIncrementer` の2引数コンストラクタも、渡した名前に `BATCH_` を付けるようになった。`BATCH_JOB_INSTANCE_SEQ` を直接渡している独自コードでは `BATCH_BATCH_JOB_INSTANCE_SEQ` になる。
   - コレクションの事前準備と既存データの移行は「入力からは確認できない」と明記する。
6. **表と図を入れる。**
   - 表(採用): 既定値と、カスタム例(`MYAPP_` など、例であることを明記)の名前の対応。対象は `JOB_INSTANCE`、`JOB_EXECUTION`、`STEP_EXECUTION`、`SEQUENCES` の4コレクションと、3つのシーケンス名(`_id` の値)。両者は区別して示す。
   - PlantUML(1点採用): 設定から `BatchRegistrar`、`MongoJobRepositoryFactoryBean`、各DAO、コレクションへプレフィックスが伝わるシーケンス図またはコンポーネント図。mdに埋め込む。
   - 状態遷移図(不採用): ジョブの実行状態は変わらないため。
7. **issue と diff の齟齬を確認して書く。**
   - 中心の要望である `collectionPrefix` の追加は一致しており、見える範囲に矛盾はない。
   - issue に明記のない変更(`MongoDefaultBatchConfiguration`、`MongoJobExplorerFactoryBean`、採番への対応)は、矛盾ではなく「実装で広がった範囲」と書く。
   - diff が途中で切れており、確認が見える範囲に限られることも書く。
8. **体裁を整える。** クラス名とメソッド名はバッククォートで囲む。issue と PR のURLは入力のものを維持し、`#` 参照は writer 側の実行契約に従う。

## 5. 検証方法

実行するのは記事と入力の突き合わせで、ビルドやテストは不要。

- **構成:** 3つの見出しがそろい、「バグの発生タイミング」がない。
- **正確性:** クラス名、メソッド名、既定値 `BATCH_`、コレクション名、シーケンス名を `input_diff.txt` で検索し、一致を確認する。
- **根拠:** 各記述が issue か diff に対応する。コレクションの自動作成、データ移行、テストやドキュメントの変更を断定していない。
- **齟齬と制約:** issue と diff の比較結果と、diff の切り詰めが明記されている。
- **読者適合:** 用語の補足が1〜2文に収まり、指定方法、利点、アップグレード時の注意が具体的に書かれている。
- **表示:** PlantUML が `@startuml` と `@enduml` で閉じ、図の流れが diff の呼び出し関係と合う。表とリンクが崩れていない。
- **実行契約:** 出力形式、AI明示、`#` 参照の扱いが writer 側の指定どおりである。
