*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日 19:40:08に生成されました。*

# 非同期処理エラーの扱い方をドキュメント化する

## 課題概要

`AsyncItemProcessor` を使うステップで、処理中に起きたエラーをリスナーでどう捕捉するかをリファレンスドキュメントに説明してほしい、という要望です（[#833](https://github.com/spring-projects/spring-batch/issues/833)、影響を受けるバージョン: 4.1.0）。

`AsyncItemProcessor` は、委譲先（delegate）の `ItemProcessor` を `TaskExecutor` で非同期に実行し、結果の代わりに `Future`（後で結果や例外を取り出すための入れ物）を返します。その `Future` から結果を取り出して、委譲先の `ItemWriter` に書き込ませるのが `AsyncItemWriter` で、両者は組で使います。

この構成では、委譲先 `ItemProcessor` が例外を投げても `ItemProcessListener.onProcessError` は呼ばれません。そのため、エラーの記録などを `onProcessError` に任せているバッチを非同期化すると、そこでは処理側の例外を拾えなくなります。代わりに、書き込み側の `ItemWriteListener.onWriteError` が呼ばれます。

関連リンク:
- [BATCH-2773](https://jira.spring.io/browse/BATCH-2773?redirect=false)（本件の元の課題）
- [BATCH-2371](https://jira.spring.io/browse/BATCH-2371)（`AsyncItemProcessor` を使用すると `onProcessError` が呼び出されない）
- [PR 366 のコメント](https://github.com/spring-projects/spring-batch/pull/366#issuecomment-437273137)（ドキュメント更新が必要という議論）

## 原因

**`onProcessError` が呼ばれない仕組み**

委譲先 `ItemProcessor` の例外は、その場ではスローされず `Future` に格納されます。例外が表に出るのは、書き込み時に `AsyncItemWriter` が `Future` から結果を取り出すときで、ここで元の処理例外が再スローされます。つまり、処理で起きた例外が、ステップからは書き込み時のエラーとして扱われます。

```plantuml
@startuml
participant Step
participant AsyncItemProcessor
participant "委譲先\nItemProcessor" as Delegate
participant Future
participant AsyncItemWriter
participant ItemWriteListener

Step -> AsyncItemProcessor : アイテムを処理
AsyncItemProcessor --> Step : Future を返す
AsyncItemProcessor -> Delegate : 非同期で処理を実行
Delegate --> Future : 例外を格納
note right of Future
  ItemProcessListener.onProcessError は
  呼ばれない
end note
Step -> AsyncItemWriter : Future のチャンクを書き込み
AsyncItemWriter -> Future : 結果を取り出す
Future --> AsyncItemWriter : 例外
AsyncItemWriter --> Step : 元の処理例外を再スロー
Step -> ItemWriteListener : onWriteError
@enduml
```

**ドキュメント上の不足**

javadoc には `ItemProcessListener.onProcessError(Object, Exception) will not be called`（呼ばれない）と書かれていましたが、代わりにどう対処すればよいかは示されていませんでした。

## 対応方針

[PR [#5607](https://github.com/spring-projects/spring-batch/issues/5607)](https://github.com/spring-projects/spring-batch/pull/5607) では、リファレンスの `asynchronous-processing.adoc` に「Handling Processing Errors」の節が追加されています。変更はドキュメントのみで、本体の実行時の挙動は変わりません。

**追加された対処方法**

ステップに `ItemWriteListener` を登録し、`onWriteError` でエラーを扱います。次は追加されたリファレンスのサンプルからの抜粋です。

このサンプルは新しい版のAPIで書かれています（本件のマイルストーンは 6.1.1）。4.x では `onWriteError` の引数が `Chunk` ではなく `List` なので、使用中の版に合わせて読み替えてください。

```java
@Bean
public ItemWriteListener<Future<String>> asyncErrorListener() {
    return new ItemWriteListener<>() {
        @Override
        public void onWriteError(Exception exception, Chunk<? extends Future<String>> items) {
            System.err.println("Processing or writing failed: " + exception.getMessage());
        }
    };
}
```

このリスナーをステップ定義の `.listener(asyncErrorListener)` で登録します。使うときは次の点に注意してください。

- `onWriteError` は委譲先 `ItemWriter` の例外も受け取ります。委譲先 `ItemProcessor` で入力アイテムを持たせたカスタム例外を投げ、`onWriteError` の `exception` がその型かを `instanceof` で調べると、処理エラーを書き込みエラーと区別でき、失敗したアイテムも取り出せます。
- 引数の `Chunk` に入っているのは、元の入力アイテムではなく `Future` です。

**あわせて行われた修正**

サンプルは、委譲先をコンストラクタ引数で渡す形に直されました。`setDelegate` を使う既存の設定が使用中の版で動くかは、この変更だけでは判断できないため、アップグレード時はその版の API を確認してください。

**issue の要望と実際の変更の違い**

- 中心の要望である「処理エラーを捕捉する方法の説明」は、PR [#5607](https://github.com/spring-projects/spring-batch/issues/5607) で対応されています。ただし、`onProcessError` が呼ばれるようになるわけではなく、`onWriteError` で扱う方法を示したものです。
- サンプルのコンストラクタ方式への変更や誤記修正は、issue に記載のない追加の変更です。
- issue では対処方法の例として [PR 366 の例](https://github.com/spring-projects/spring-batch/pull/366#issuecomment-436929835) が挙げられています（今回追加された方法と同じかは未確認です）。
