*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:07:05に生成されました。*

# KafkaItemWriterが失敗した送信のfutureを複数回の書き込みにわたって保持し続ける

## 課題概要

`KafkaItemWriter` で一度送信に失敗すると、その失敗情報がライター内に残り、次の `write()` が自身の送信はすべて成功していても失敗することがあるバグです（[#5661](https://github.com/spring-projects/spring-batch/issues/5661)）。リトライやスキップを設定したステップでは、一時的な送信エラーが解消してもリトライ回数を使い果たしたり、有効なアイテムまでスキップとして数えられたりします。

**前提となる用語**

- **送信のfuture**: `KafkaTemplate` の送信は非同期で、送信メソッドは結果を後から受け取るための `CompletableFuture` を返します。`KafkaItemWriter` はこれをリストにため、`flush()` でまとめて結果を確認します。
- **フォールトトレラントなステップ**: リトライやスキップを設定し、例外が起きても処理を継続できるステップです。書き込み失敗後も同じライターインスタンスを再利用するため、ライター内に残った状態の影響を受けます。
- **スキャン**: チャンクの書き込みに失敗した後、アイテムを1件ずつ書き込み直して、問題のあるアイテムを特定する動作です。

**修正前の動作**

```plantuml
@startuml
participant "ステップ" as Step
participant "KafkaItemWriter" as Writer
participant "futureのリスト" as Futures
participant "KafkaTemplate" as Template

== 1回目のwrite()（送信に失敗） ==
Step -> Writer : write(チャンク1)
Writer -> Template : 送信
Template --> Writer : future1（失敗）
Writer -> Futures : future1を追加
Writer -> Futures : future1の結果を確認
Futures --> Writer : ExecutionException
Writer --> Step : ExecutionException
note over Futures : クリアされず\nfuture1が残る

== 2回目のwrite()（送信はすべて成功） ==
Step -> Writer : write(チャンク2)
Writer -> Template : 送信
Template --> Writer : future2（成功）
Writer -> Futures : future2を追加
Writer -> Futures : 残っているfuture1を先に確認
Futures --> Writer : 1回目のExecutionException
Writer --> Step : ExecutionException
note over Step : 送信は成功しているのに\n書き込み失敗と判定される
@enduml
```

**ステップへの影響**

issueでは、アイテム数6、チャンクサイズ3のチャンク指向ステップで次の結果が報告されています。

| シナリオ | 設定 | 実際の送信失敗 | 修正前の結果 | 期待される結果 |
|---|---|---|---|---|
| スキップ | `skip(ExecutionException.class)`、`skipLimit(10)` | `i3` のみ | `read=6`、`write=0`、`skip=6` で完了 | `write=5`、`skip=1` で完了 |
| リトライ | `retryLimit(3)` | `i2` が1回 | `write=0` でステップ失敗 | `write=6` で完了 |

スキップの例では、`i3` の失敗したfutureがリストに残ります。そのため、その後の1件ずつの書き込み直し（スキャン）や次のチャンクの書き込みでも同じ例外が再スローされ、正常なアイテムまでスキップ扱いになります。

特に注意したいのはスキップの例です。残り5件はKafkaから確認応答を受けているのに、ステップ上は全件スキップと記録されます。つまり、**ステップの件数と実際にKafkaへ送信された件数が食い違います**。スキップ件数をもとに再送や監視をしているジョブでは、判断を誤るおそれがあります。

## 原因

`KafkaItemWriter` は送信のfutureをインスタンスフィールド `completableFutures` に保持しますが、そのクリアは `flush()` の最後でしか行われていませんでした。そのため、次のいずれかの経路で例外が発生するとクリア処理に到達せず、futureが残ります。

| 経路 | クリアされない理由 |
|---|---|
| futureの待機中に例外が発生、またはタイムアウトする | `flush()` の途中で抜ける |
| `KafkaTemplate.flush()` が例外をスローする | `flush()` の途中で抜ける |
| チャンクの途中で、送信メソッドの呼び出し自体が例外をスローする（それより前に送信したアイテムのfutureはリストに残る） | `flush()` が一度も呼び出されない |

3行目のような同期的な失敗とは、futureが返る前に、送信メソッドの呼び出し中に例外が発生することです。

次の `write()` は、自身のfutureより先に残っているfutureを確認するため、過去の失敗を再びスローします。また、クリアされないまま後続の呼び出しがfutureを追加し続けると、リストが増大する可能性もあります。

## 対応方針

issueが求めているのは、失敗した `write()` が、次の `write()` で確認されるfutureを残さないことです。[PR [#5662](https://github.com/spring-projects/spring-batch/issues/5662)](https://github.com/spring-projects/spring-batch/pull/5662) のdiffでは、`KafkaItemWriter` に `write(Chunk)` のオーバーライドを追加し、`finally` で必ずリストをクリアするようにしています。

```java
@Override
public void write(Chunk<? extends T> chunk) throws Exception {
	try {
		super.write(chunk);
	}
	finally {
		this.completableFutures.clear();
	}
}
```

`flush()` の中だけでなく `write()` 全体を囲んでいるため、`flush()` が呼び出されない経路も含め、上記の3経路すべてでfutureが破棄されます。発生した例外は握りつぶされず、これまでどおり呼び出し元に伝わるので、リトライやスキップの判定対象となる例外は変わりません。

**追加されたテスト**

`KafkaItemWriterTests` に、次の7件の回帰テストが追加されています。

| 観点 | 確認している内容 |
|---|---|
| 失敗を持ち越さないこと（4件） | 非同期の送信失敗、同期的な送信失敗、`KafkaTemplate.flush()` の失敗、タイムアウトの後でも、次の `write()` が成功する |
| 元の例外が維持されること（3件） | 非同期の送信失敗、同期的な送信失敗、割り込み（`InterruptedException`）で、元の例外が呼び出し元に伝わる。割り込みでは次の `write()` の成功も確認する |

**issue本文とdiffの整合性**

原因と修正内容に齟齬はありません。ただし、テストの範囲には次の違いがあります。

- issueに記載されたテスト例は非同期の送信失敗の1件ですが、PRでは他の失敗経路と例外の維持まで対象を広げています。
- 上の表のステップ単位のシナリオ（スキップ・リトライ）は、PRのテストには含まれていません。「期待される結果」はissueに記載された期待値であり、修正後の実測値ではありません。

**利用者への影響と注意点**

- 主に影響を受けるのは、`KafkaItemWriter` を使い、リトライまたはスキップを設定しているジョブです。
- 修正はライブラリ側で行われるため、修正を含むバージョン（マイルストーンは6.1.1）への更新で対応します。diffを見る限り、設定や呼び出し方の変更は不要です。該当するジョブがある場合は、更新前に、スキップ件数やリトライ上限到達による失敗が実際の送信結果と合っているかを確認してください。
- producerに渡し済みの送信は、`write()` が失敗してもキャンセルされません（追加されたJavadocに明記）。
- 非トランザクションの書き込み（Kafkaのトランザクションを使わずに送信する場合）では、失敗前に送信されたレコードが、リトライやスキャンで重複して送信される可能性があります。この重複はissueの対象外とされており、今回の修正では防げません。必要に応じて、受信側で同じレコードを複数回処理しても問題ないようにしてください。

## バグの発生タイミング

**バグが発生したSpring Batchのバージョン**

| バージョン | 確認の程度 |
|---|---|
| 6.1.0-SNAPSHOT（`main` の `84bc35860`） | 報告者が再現を確認 |
| `v6.0.5`、`v5.2.4` | `flush()` の最後でしかリストをクリアしない同じ実装になっている（ソースの比較のみで、再現は未確認） |

最初にバグが発生したバージョンは、入力情報からは特定できません。修正対象のマイルストーンは6.1.1です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.xのどのバージョンに修正が入るかは記載がありません。

**バグが発生したコミット**

入力情報からは特定できません。`84bc35860` は再現を確認したリビジョンで、混入コミットとは限りません。
