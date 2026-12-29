*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:31:02に生成されました。*

# リトライ可能な読み取りと前進専用(forward-only)セマンティクスとの互換性を明確化

## 課題概要

[#5510](https://github.com/spring-projects/spring-batch/issues/5510) は、「チャンク処理での読み取りのリトライは、前進専用(forward-only)のリーダーと両立しないのではないか」という報告です。参照PRの [#5628](https://github.com/spring-projects/spring-batch/pull/5628) では、リトライの仕組み自体は変更されていません。代わりに、ページング系リーダーがページの取得に失敗した後、同じ位置から読み直せるように修正されました。報告例のような自作リーダーの挙動は、この修正では変わりません。

### 前提となる用語

| 用語 | 補足 |
|---|---|
| `ChunkOrientedStep` | チャンク指向のステップの実装。`doRead`メソッドにアイテム読み取りのリトライ処理がある |
| 前進専用(forward-only) | `read()`を呼ぶたびに次の要素へ進み、前の要素には戻らないというリーダーの性質 |
| `RetryPolicy` | 失敗した処理を再実行する条件や回数を決める。接続の切断やロック待ちなど、再実行で回復し得る一時的な障害向け |
| `SkipPolicy` | 失敗したアイテムを飛ばして続行してよいかを決める。不正データなど、何度実行しても失敗するもの向け |

### 報告された現象

報告例のリーダー`ExempleItemReader`は`ListItemReader`を継承し、`super.read()`で要素を取り出した**後に**、数値かどうかを検証しています。`"1"`、`"Poison pill"`（処理すると必ず失敗する不正データのたとえ。ここでは数値に変換できない文字列）、`"2"`…の順に読むと、次のようになります。

1. `"Poison pill"`の検証で`NumberFormatException`が発生する
2. リトライで`read()`が再度呼ばれるが、リストの位置はすでに進んでいるため、次の`"2"`が返る
3. `"2"`は正常なので、リトライは「成功」とみなされる（`RetryListener#onRetrySuccess`）

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "リトライ処理" as Retry
participant "ExempleItemReader" as Reader

Step -> Retry : アイテムの読み取り
Retry -> Reader : read()
Reader -> Reader : super.read()で"Poison pill"を取り出す\n（位置が進む）
Reader --> Retry : NumberFormatException
Retry -> Retry : beforeRetry
Retry -> Reader : read()（リトライ1回目）
Reader -> Reader : super.read()で"2"を取り出す
Reader --> Retry : "2"
Retry -> Retry : onRetrySuccess（result=2）
Retry --> Step : "2"
Step -> Step : afterRead（item=2）
note over Step, Reader
"Poison pill"は再度読まれず、
スキップとしても扱われない
end note
@enduml
```

報告されたログには`ItemReadListener#onReadError`の出力がありません。つまり、リスナーで読み取りエラーを監視していても、`"Poison pill"`が処理対象から抜けたことに気づきにくい状態です。

報告者は、次のどちらかの動作を期待していました。

- 読み取りをリトライするオプションを廃止する
- リトライ時に同じ要素を読み直し、上限に達したら`onReadError`を呼んでからスキップ可否を判定する

### メンテナーの見解

- **リトライの用途が違う**：`NumberFormatException`は一時的な障害ではなく、何度リトライしても失敗する。`RetryPolicy`ではなく`SkipPolicy`で扱うべきものである。
- **リトライと前進専用は両立する**：リーダーが、アイテムを正常に返す直前まで内部の位置を進めなければ安全である。ただし、これはリーダーの実装者が守るべき約束事であり、フレームワークは違反を検出しない。たとえば、要素を取り出す前に検証し、問題がなければ位置を進める。

## 原因

原因は、報告例に関するものと、diffから読み取れる標準リーダーのものに分けられます。

### 報告例の原因

- `ExempleItemReader`が、検証の前に`super.read()`で位置を進めていた
- 一時的な障害ではない`NumberFormatException`を、リトライ対象に設定していた
- [リーダーに関するリファレンス](https://docs.spring.io/spring-batch/reference/readers-and-writers/item-reader.html)は前進専用の想定とロールバック時の例外に触れているものの、リトライについては説明していなかった。メンテナーは、これが「根本的な非互換」という解釈につながったとみている

### 標準のページング系リーダーの問題（diffより）

ページング系リーダーは、データをページ単位でまとめて取得し、`read()`のたびに1件ずつ返します。このページ取得が途中で失敗したとき、内部状態が元に戻らない箇所がありました。

- **`JdbcPagingItemReader`**：次ページの開始位置を表す`startAfterValues`を、行をマッピングするたびに、`rowMapper.mapRow()`の呼び出しより先に更新していた。そのため、ページの途中で失敗しても開始位置だけが進んでいた。
- **`AbstractPagingItemReader`**：ページ取得に失敗しても、ページの内容を保持する`results`を元に戻していなかった。このため、失敗したページが再取得されない場合があったと推測される（再取得の判定条件はdiffに含まれていない）。同じく推測だが、先頭ページの取得に失敗すると、リトライ時にデータなしと判断され、0件のまま読み取りが終わるおそれがある。
- **`JpaPagingItemReader`**：ページ取得の失敗時にロールバックしておらず、失敗したページのトランザクションが、開いたまま残る可能性があった。diffだけでは確定できないが、残ったトランザクションが原因で、リトライ時の読み直しも失敗するおそれがあると推測される。

## 対応方針

### 変更内容

[PR [#5628](https://github.com/spring-projects/spring-batch/issues/5628)](https://github.com/spring-projects/spring-batch/pull/5628) では、「ページの取得が成功するまで先に進まない」ように3つのクラスが修正されました。

| クラス | 修正後 | 効果 |
|---|---|---|
| `AbstractPagingItemReader` | `RuntimeException`の発生時に`results`を`null`に戻し、例外を再スローする | 次の`read()`で同じページを読み直す |
| `JdbcPagingItemReader` | ソートキーの値を一時的に保持し、ページ全体を読み終えてから開始位置（`startAfterValues`）に反映する | 途中で失敗しても開始位置が進まない |
| `JpaPagingItemReader` | 失敗時に`transacted`（ページの読み取りをリーダー自身のトランザクション内で行うかを決める設定）が有効でトランザクションがアクティブならロールバックする | 失敗したページのトランザクションを残さない |

### 修正前後の動作例（JDBC）

追加されたテストと同じ条件（ページサイズ2、ID 1〜5、ID=4のマッピング中に1回だけ接続エラー）で比較します。修正後の結果はテストで検証されています。修正前の結果は、diffから読み取った推測です。

```plantuml
@startuml
start
:1ページ目（ID 1、2）を読む
startAfterValues は ID=2;
:2ページ目（ID 3、4）を取得し、
ID=4のマッピング中に失敗;
if (修正の前後) then (修正前・推測)
  :startAfterValues は ID=4 に進んでいる;
  :再度read()すると、ID=4より後を取得;
  :5 だけが返り、3 と 4 が欠落;
else (修正後)
  :startAfterValues は ID=2 のまま;
  :再度read()すると、ID=2より後を取得;
  :3、4、5 が欠落なく返る;
endif
stop
@enduml
```

### 追加されたテスト

- `JdbcPagingItemReaderReadFailureTests`：先頭ページの接続失敗後と、2ページ目のマッピング中の失敗後に、欠落なく読み直せること（2件）
- `JpaPagingItemReaderReadFailureTests`：先頭ページのクエリ失敗後に、全件を読めること（1件）

### issueの議論と実際の修正の違い

issueの議論とdiffの内容には、次の違いがあります。

- メンテナーはリファレンスとJavadocの更新を検討するとしていたが、このPRには含まれていない。別途更新されたかは入力情報からは確認できない。
- diffに`ChunkOrientedStep`の変更はなく、報告者が挙げた2案はどちらも採用されていない。

### 業務への影響

- **ページング系リーダーで読み取りをリトライしている場合**：`faultTolerant()`と`retryPolicy(...)`を設定したステップで、`JdbcPagingItemReader`や`JpaPagingItemReader`を使っている場合が該当する。ページ取得中の一時的な障害からリトライで回復しやすくなる。特にJDBCでは、エラーなしにデータが欠落するリスクが減る。修正は6.1.0-M2に含まれる。6.0.xを使っている場合は、適用済みかをリリースノートで確認し、それまでは入力件数と読み取り件数（`readCount`）を突き合わせて欠落がないか確かめる。
- **自作リーダーを使っている場合**：アイテムを正常に返せると確定するまで、内部の位置を進めない実装になっているかを確認する。`super.read()`の後で検証や変換をしている場合は要注意。
- **例外の設定**：フォーマット不正などのデータの問題はスキップ、接続断などの一時的な障害はリトライに振り分ける。報告例のように同じ例外を両方に設定すると、スキップの前にリトライが働く。報告例のように位置を先に進めるリーダーでは、リトライで次の要素が読めて「成功」になるため、不正データはスキップとして扱われず、`onReadError`も呼ばれないまま抜け落ちる。

## バグの発生タイミング

| 項目 | 内容 |
|---|---|
| バグが報告されたバージョン | Spring Batch Core 6.0.4（Spring Boot Batch 4.1.0）。問題が最初に混入したバージョンとは限らない |
| バグが発生したコミット | 入力情報からは特定できない |
| 修正のPR（参考） | [#5628](https://github.com/spring-projects/spring-batch/pull/5628) |
| マイルストーン | 6.1.0-M2 |
| バックポート | `for: backport-to-6.0.x`ラベルが付いているが、6.0.xへの適用状況は入力情報からは確認できない |
