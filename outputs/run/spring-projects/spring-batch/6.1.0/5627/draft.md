## 課題概要

ページングリーダーのページクエリが一時的な障害で失敗したとき、`read()` をリトライするとアイテムが警告なしに失われるバグです。最初のページクエリで失敗すると、ステップは1件も読まずに `COMPLETED` で終わります。ジョブのステータスだけを監視している運用では、データの欠落に気づきにくい問題です。

**用語の補足**

- **ページングリーダー**: `JdbcPagingItemReader` や `JpaPagingItemReader` のように、一定件数（ページサイズ）ごとにクエリを発行して読み込むリーダーです。
- **フォールトトレラントステップのリトライとスキップ**: `faultTolerant()` を指定したステップでは、指定した例外が発生したときに処理を再試行（リトライ）したり、失敗した分を飛ばして続行（スキップ）したりできます。

issue で報告されている症状は次の3つです。

| 失敗の状況 | 対象リーダー | リトライ後の結果 |
|---|---|---|
| 最初のページクエリが失敗 | `JdbcPagingItemReader` / `JpaPagingItemReader` | `read()` が `null` を返し、0件のままステップが完了する |
| 一部の行をマッピングした後にページクエリが失敗（行のフェッチ中の接続切断など） | `JdbcPagingItemReader` | 最後にマッピングした行の次から続行する |
| 2ページ目以降の読み込みをリトライ | `JpaPagingItemReader` | `IllegalStateException: Resource-local transaction already active` で失敗する（[#1665](https://github.com/spring-projects/spring-batch/issues/1665) でも報告） |

再現例では、10行のテーブルを `JdbcPagingItemReader`（チャンクサイズ4、ページサイズ4）で読み込みます。最初のクエリが `SQLTransientConnectionException` で1回失敗すると、リトライを設定していても `readCount=0`、`writeCount=0` で `COMPLETED` になります。一方、2番目のページクエリが失敗した場合は、10件すべてが書き込まれます。

```plantuml
@startuml
title 最初のページクエリが失敗した場合（修正前）
participant "ステップ" as Step
participant "ページングリーダー" as Reader
database "DB" as DB

Step -> Reader : read()
Reader -> DB : 1ページ目のクエリ
DB --> Reader : 一時的な接続エラー
Reader --> Step : 例外
note over Step : リトライ対象の例外なので再試行
Step -> Reader : read()（リトライ）
Reader --> Step : null（データの終わりを示す）
note over Step : readCount=0 / writeCount=0 のまま\nCOMPLETED で終了
@enduml
```

`ItemReader` が返す `null` は「読み込むデータがもうない」という意味です。そのため、ステップは異常と判断せずに正常終了します。

期待される動作は、ページクエリが失敗してもリーダーが元の位置にとどまり、リトライされた `read()` が同じ次のアイテムを返すことです。

## 原因

### ページングリーダーのリトライでアイテムが失われる問題（issue の主題）

[#5510](https://github.com/spring-projects/spring-batch/issues/5510) で追加されたリファレンスの [Retry and `ItemReader`](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/retry-logic.html#retryLogicAndReaders) には、組み込みのページングリーダーは「現在位置はそのクエリが成功して初めて進む」ため、安全にリトライできると書かれています。しかし実際の動作はこの説明と異なり、クエリが失敗した後のリトライは元の位置から再開されませんでした。

`JpaPagingItemReader` では、失敗したページのトランザクションが開いたままになることも、リトライが失敗する原因です。

なお、リーダー内部のどの処理が位置ずれを起こすのかは、issue 本文にも diff にも記載がなく、確認できません。

### 再起動位置がずれる問題（diff が扱う範囲）

`ChunkOrientedStep` は、スキップした読み込みを常に「リーダーが1件進んだ」ものとして数えていました。ページクエリの失敗のようにリーダーが進まないスキップまで数えると、再起動時の再開位置が実際より先にずれます。

## 対応方針

### issue が求める対応

ページクエリが失敗してもリーダーの位置を変えず、リトライで同じアイテムを返すようにすることです。issue のコメントでは、対応する PR として [#5628](https://github.com/spring-projects/spring-batch/issues/5628) が挙げられています。

### diff（PR #5714）の対応

入力の diff は [PR #5714](https://github.com/spring-projects/spring-batch/pull/5714) のもので、チャンクのスキャン中に失敗したステップの再起動位置を補正しています。

- **スキャン**: チャンクの書き込みに失敗したとき、アイテムを1件ずつ書き込み直して、問題のあるアイテムを特定する処理です。
- **オフセット**: スキャンの途中で失敗した場合に、保存済みの読み込み位置から何回分の読み込みが処理済みかを示す値です。再起動時は、この回数だけ読み直してから処理を再開します。

`ChunkOrientedStep` には、読み込みの前後でリーダーのアイテム件数を比べる処理が追加されました。

- `readerItemCount()`: リーダーが `AbstractItemCountingItemStreamItemReader` を継承していれば現在のアイテム件数を、それ以外なら `-1` を返します。
- `readerMoved()`: 件数が変わったかどうかで、リーダーが進んだかを判定します。件数を取得できない場合は「進んだ」とみなします。

この判定を、読み込みスキップ時の `recordRead()` の呼び出しと、再起動時に読み直しを行う `positionReaderAfterScannedItems()` で使います。

| 場面 | 変更前 | 変更後 |
|---|---|---|
| 件数が変わらない読み込みスキップ | オフセットに数える | 数えない |
| 再起動時の読み直しで、件数が変わらないスキップ可能な失敗が発生 | 1回分読んだものとして続行 | `ItemStreamException` で再起動が失敗 |
| 件数を取得できないリーダー（ラップされたリーダーを含む） | 進んだとみなす | 変更なし |

再起動を失敗させるのは、読み直しにはスキップ上限が効かず、同じ失敗を際限なく繰り返すおそれがあるためです。

```plantuml
@startuml
title 読み込みスキップ時の判定（修正後）
start
:読み込み前のアイテム件数を記録;
:リトライしても読み込みに失敗し、スキップ;
if (件数を取得できるリーダー？) then (はい)
  if (件数が変わった？) then (はい)
    :recordRead() で\nオフセットの対象に数える;
  else (いいえ)
    :数えない;
  endif
else (いいえ)
  :進んだとみなし\nrecordRead() で数える;
endif
stop
@enduml
```

**具体例（追加テストより）**: アイテム1〜6を、1チャンクあたり6回の読み込みで処理します。

1. 最初のページクエリが2回失敗し、読み込みが1回スキップされます。リーダーは進まず、チャンクは残り5回で読んだ1〜5になります。
2. スキャンで1と2を書き込み、3をスキップし、4でステップが失敗します。
3. 修正後は、再起動すると4から再開し、最終的に1、2、4、5、6が書き込まれます。

変更前は、手順1のスキップもオフセットに数えます。そのため再起動は5から始まり、4が失われていたと考えられます（diff の処理内容からの推測です）。

追加テストではこのほか、途中のページでの失敗、並行処理、再起動中の失敗とその次の再起動での回復、件数を公開しないリーダーを確認しています。

### issue と diff の齟齬

- issue の主題はページングリーダーの位置ずれですが、diff の変更対象は `ChunkOrientedStep` の再起動に関わる処理とそのテストだけです。`JdbcPagingItemReader` と `JpaPagingItemReader` の変更は含まれません。
- issue のコメントが挙げる PR は [#5628](https://github.com/spring-projects/spring-batch/issues/5628) ですが、入力の diff は [PR #5714](https://github.com/spring-projects/spring-batch/pull/5714) です。
- そのため、issue の3つの症状がどう修正されたかは、この diff からは確認できません。追加テストのコメントに「ページングリーダーは読めなかったページの先へ進まない」とあるので、リーダー側は別途修正済みと推測されます。

### 業務への影響

- 影響を受けるバージョンで、ページングリーダーに読み込みのリトライを設定しているジョブは確認の対象です。`COMPLETED` でも `readCount` が想定より少ない実行がないかを見ると、欠落に気づく手がかりになります。
- `AbstractItemCountingItemStreamItemReader` を継承していない独自リーダーや、別のクラスでラップしたリーダーには、今回の件数による判定が効きません。失敗時に位置が進まないリーダーでは、再起動位置のずれが残る可能性があります。
- 再起動時の読み直しで同じページクエリが失敗し続けると、再起動は `ItemStreamException` で失敗します。追加テストでは、障害の解消後にもう一度再起動すれば、正しい位置から再開できています。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.0〜6.0.6 および 6.1.0-RC1（issue の記載による）。5.x 以前への影響は記載がなく、確認できません。
- **バグが発生したコミット**: issue と diff に記載がなく、特定できないため、リンクは掲載していません。
- **修正先**: マイルストーンは 6.1.0 です。6.0.x 向けにはバックポート用のラベル（`for: backport-to-6.0.x`）が付いていますが、反映されるバージョンは確認できません。
