# リモートパーティショニングにおけるジョブ実行リスナーの呼び出し順序の誤り

**Issue番号**: #4133
**状態**: closed | **作成者**: kianjavadi | **作成日**: 2022-06-16
**ラベル**: type: bug, in: integration, has: minimal-example, api: breaking-change
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4133

## 内容

**バグの説明**
Kafkaをミドルウェアとしてリモートパーティショニングを使用しています。マネージャーが1つ、ワーカーが3つあります。それに応じて、マネージャーの入力トピックには1つのパーティションが、ワーカーの入力には3つのパーティションが割り当てられています。

マネージャーはジョブを受け取り、複数の`ExecutionContext`を作成して、それらをKafka経由で送信します。ワーカーはそれぞれのステップの処理を開始し、処理の終了時にメッセージを送信します。マネージャーはワーカーの結果を集約し、すべてのワーカーが完了していればジョブを完了させると判断します。ここまでは問題ありません。

ここで、最初に完了までに長い時間を要する長時間実行ジョブを実行し、その後、すぐに終わる小さなジョブを実行するとします。当然ながら2番目のジョブの方が先に終了して完了シグナルを送信し、マネージャーはこのメッセージを消費して処理を続行します。`AggregatingMessageHandler`も確認しましたが、完了メッセージは2番目のジョブ（短時間で終わる方）のみに関連するものでした。`jobExecutionId`を確認しました。

ここで問題が発生します。`afterJob`メソッドを持つ`JobListener`があるのですが、このメソッドは、2番目のジョブ（完了シグナルが送信された、短時間で終わる方）ではなく、最初のジョブ（ワーカーがまだ処理中の、長時間実行される方）に対して実行されるのです！これは`jobExecutionId`を見ればわかります。最初のジョブの完了シグナルがあることはログで一度も確認していないので、本当に奇妙です。

しばらくして最初の長時間実行ジョブが終了すると、最後のワーカーが完了メッセージを送信し、マネージャーはジョブを終了すると判断しますが、今度は`JobListener`が2番目のジョブ（短時間で終わる方）に対して実行されます！

何が問題なのか理解できませんでした。おそらく設定ミスだと考えたいところですが、コードをデバッグし、`AggregatingMessageHandler`と、ワーカーおよびマネージャーのTRACEログを確認したところ、メッセージは正常に送信されており、メッセージには何も問題がないことがはっきりとわかります。

**環境**
`spring-batch`を`spring-boot 2.5.6`、Java 11、MySQL 8、Kafka 3とともに使用しています。

**再現手順**
[こちら](https://github.com/javadi91m/remote-partitioning-kafka)に実行可能なサンプルプロジェクトがあります。ジョブの実行方法の説明はreadmeファイルにあります。
まず、長いジョブを実行します: POST http://localhost:28080/job?minId=10&maxId=28
次に、短いジョブを実行します: POST http://localhost:28080/job?minId=28&maxId=30
短いジョブの方が先に終了しますが、古い方のジョブがまだワーカーで実行中であるにもかかわらず、マネージャーのログでは、古い方のジョブに対して`JobListener`がトリガーされていることが確認できます。

**期待される動作**
完了シグナルは2番目のジョブのものなので、`JobListener`も古い方のジョブではなく、2番目のジョブに対してトリガーされる必要があります。

（数日前に[StackOverflow](https://stackoverflow.com/questions/72601168/spring-batch-remote-partitioning-with-kafka-master-always-continues-the-oldest)でも同じ質問をしました。回答がないため、ここで言及することにしました）

## コメント

### コメント 1 by fmbenhassine (2022-06-17)

完全なサンプルをありがとうございます！素晴らしい出来です 👍 ただし、課題トラッカーはバグ報告と機能リクエスト専用にしておきたいと考えています。[Getting Help](https://github.com/spring-projects/spring-batch#getting-help)を参照してください。このようなサポートリクエストはStackOverflowで対応します。SOでの最初の説明について詳細をお尋ねしており、詳細をいただいたらフォローアップするつもりでした。完全なサンプルを提供していただいたので、これを使ってあなたのケースをデバッグし、できるだけ早くSOで回答します。

この課題はいったんクローズしますが、これがSpring Batchのバグであることを確認できた場合は、再オープンします。

### コメント 2 by fmbenhassine (2022-06-22)

これはSpring Batchのバグです。確かに、先に終了したジョブに対して、誤った`JobExecution`インスタンスでリスナーが呼び出されています。`JobExecutionListener`をジョブスコープにしても、この課題は解決しません。

さらなる調査のため、この課題を再オープンします。

----

補足として、添付の最小限の完全なサンプルでトピックの作成に使用するコマンドは、次のように更新する必要があります。

```
% ./kafka-topics.sh --bootstrap-server 127.0.0.1:29092 --topic requestForWorkers --create --partitions 3 --replication-factor 1
Created topic requestForWorkers.
% ./kafka-topics.sh --bootstrap-server 127.0.0.1:29092 --topic repliesFromWorkers --create --partitions 1 --replication-factor 1
Created topic repliesFromWorkers.
```

最小限の完全なサンプル:

[remote-partitioning-kafka.zip](https://github.com/spring-projects/spring-batch/files/8961224/remote-partitioning-kafka.zip)



### コメント 3 by kianjavadi (2022-08-16)

こんにちは。
この課題について何か進展はありますか？
ちなみに、これはリスナーだけの問題ではなく、次のステップ（ある場合）も誤って呼び出されます。

### コメント 4 by VishalMasali7 (2024-12-04)

これについて何か進展はありますか？


### コメント 5 by VishalMasali7 (2025-04-15)

このバグについて、その後何か進展はありますか？


### コメント 6 by futurexiong (2025-04-27)

これについて何か進展はありますか？

### コメント 7 by fmbenhassine (2025-04-28)

いいえ、残念ながらありません。ですが、次のリリースで予定に入れます。

### コメント 8 by Agniswar123 (2025-10-28)

こんにちは。単一のジョブリスナーBeanを使用されているようです。個々のジョブがそれぞれ独自のリスナーを持つように、ジョブBeanを`@stepscope`にしてみていただけますか。

### コメント 9 by fmbenhassine (2025-11-18)

> 個々のジョブがそれぞれ独自のリスナーを持つように、ジョブBeanを`@stepscope`にしてみていただけますか。

それが問題なのではありません。[こちら](https://github.com/spring-projects/spring-batch/issues/4133#issuecomment-1163280296)の私のコメントを参照してください: 「`JobExecutionListener`をジョブスコープにしても、この課題は解決しません。」（ステップスコープでもうまくいきません）。

イベントが順不同で受信されるという、類似または関連する課題があります。#4945 を参照してください。これはおそらく`MessageChannelPartitionHandler`で使用されているチャネルの実装に関連しており、`PollableChannel`ではなく`SubscribableChannel`であるべきです（ただし、これは検証が必要です。Spring Batchで適切な実装を使用していることを確実にするため、チーム内のSpring Integrationの専門家に協力を求めるつもりです）。

### コメント 10 by fmbenhassine (2026-06-03)

`SubscribableChannel`を使用すると問題が解決します。[#4945](https://github.com/spring-projects/spring-batch/issues/4945#issuecomment-4616485052)で提供されているパッチをテストしたところ、添付の再現用サンプルの問題が修正されました。

ただし、この修正には破壊的変更が必要なため、v6.1で予定します（残念ながら、v6.0に含めることはできませんでした）。

[gh4133.zip](https://github.com/user-attachments/files/28570587/gh4133.zip): 詳細な手順とログを記載したREADMEが含まれています。
