*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:49:59に生成されました）*

# リモートパーティショニングでシャットダウン中にマルチスレッドのワーカーステップがハングする

**Issue番号**: #4431
**状態**: closed | **作成者**: reluxa | **作成日**: 2023-08-10
**ラベル**: type: bug, in: core, has: minimal-example, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/4431

## 内容

**バグの説明**
リモートパーティショニングされたバッチジョブを使用し、それらを JMS 経由でワーカーに送信するアプリケーションがあります。
また、チャンクを並列に処理できるように、ワーカー側に `ThreadPoolTaskExecutor` を設定しています。
私はワーカー側のグレースフルシャットダウンの動作をテストしていました。

テストケースの 1 つは、リモート側のステップの処理時間がグレースフル期間よりも長くかかる場合に何が起こるかをテストするものでした。
この場合に期待されるシナリオは、グレースフル期間が満了した後にパーティションステップが終了し、データベース内のステップの状態が `STOPPED` になることです。

私のケースでは、アプリケーションが単にハングし始め、このシナリオでは Spring は Spring コンテキストを完全にクローズできません。`RepeatTemplate.executeInternal()` の無限ループでハングしています。これは `TaskExecutorRepeatTemplate.getNextResult()` を呼び出し、そこで `runnable.expect()` の呼び出しを試み、それが `queue.expect();` を呼び出します。Spring はすでにすべてに割り込みをかけようとしているため、この呼び出しは `InterruptedException` で失敗し、その後 `RepeatException` に変換されます。

https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/support/RepeatTemplate.java#L204-L217

ここでは、いくつかの点で失敗する可能性があります:
- doHandle が `DefaultExceptionHandler` を呼び出す
https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/exception/DefaultExceptionHandler.java#L37-L39
これはカスタムの `ExceptionHandler` でオーバーライドできるため、NPE はスローされなくなります。

- DEBUG が有効な場合、アンラップされた throwable が `null` であるため、ここでも NPE がスローされる可能性があります
https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/support/RepeatTemplate.java#L288-L290
これも DEBUG をオフにすることで修正できます。

- そして最後にここです:

https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-infrastructure/src/main/java/org/springframework/batch/repeat/support/RepeatTemplate.java#L215-L217

`running` が false に設定されることを期待していますが、そうはならず、`RepeatContext` は依然として完了していません。

- リフレクションを使用して、アプリケーションのシャットダウン中に `context.setTerminateOnly()` を呼び出す `RepeatListener` を `RepeatTemplate` に追加することができました。これにより、ここでの無限ループを抜けることができますが、その後 `AbstarctStep` で、この `RepeateException` から原因を取り出した後に、再び null を再スローしようとします
https://github.com/spring-projects/spring-batch/blob/e6c27273fa2b3713c6f2d472bf3de1b18f8e5eba/spring-batch-core/src/main/java/org/springframework/batch/core/step/AbstractStep.java#L232


**環境**
できるだけ詳細な情報を提供してください: Spring Batch のバージョン、Java のバージョン、使用しているデータベース(ある場合)など
- openjdk version "17.0.7" 2023-04-18 LTS
- Spring Batch 5.0.2
- Spring Boot 3.1.1
- PostrgeSQL 15.3

**再現手順**
上記を参照してください

**期待される動作**
- グレースフル期間の後、Spring は `ApplicationContext` を強制的にクローズできること
- NPE やその他の例外がスローされないこと。
- 関連するステップの状態が、データベースに `STOPPED` 状態で保存されること。

**最小限の完全な再現可能なサンプル**
未定です。このための最小限のサンプルを作成してみます。
[springbatchissue.zip](https://github.com/spring-projects/spring-batch/files/12321216/springbatchissue.zip)
再現手順:
- 解凍する
- `./gradlew jibDockerBuild` を実行して docker イメージを作成する
- `docker-compose up` を使用してスタックを起動する
- ワーカーのログを確認し、ワーカーが最初のメッセージを受信した直後に `kill -15 1` を実行して kill する

グレースフル期間が終了してもアプリが終了しないことがわかります。`kill -3 1` を実行すると、無限ループでハングしていることがわかります


## コメント

### コメント 1 by mdallos (2024-02-26)

この課題について何か進展はありますか?

### コメント 2 by vishnumurthy-nd (2025-08-07)

この課題について何か進展はありますか? 私も同様の問題に遭遇しています。EC2 マシンのシャットダウンが開始されたときに、実行中のすべてのジョブがグレースフルに実行を停止するようにし、ジョブを再起動した際に新しいマシンでデータ処理が継続されるようにしたいと考えています

### コメント 3 by fmbenhassine (2025-08-08)

> `RepeatTemplate.executeInternal()` の無限ループでハングしています。これは `TaskExecutorRepeatTemplate.getNextResult()` を呼び出し、そこで `runnable.expect()` の呼び出しを試み、それが `queue.expect();` を呼び出します。

これは、`TaskExecutorRepeatTemplate` に依存しなくなる、チャンク指向処理モデルの新しい実装で修正されると考えています(#3950 を参照)

これを v6 で計画し、新しい実装で課題が修正されるかどうかを確認します。修正されない場合は、このケースをデバッグし、必要に応じて修正します。

### コメント 4 by fmbenhassine (2025-10-20)

この件について簡単に最新状況をお知らせします。まず、@reluxa さん、この課題を報告し、サンプルを提供していただきありがとうございます!

> ここでは、いくつかの点で失敗する可能性があります:

チャンク指向処理モデルの現在の実装であなたのサンプルをデバッグしたところ、私も同じ結論に達しました。前述のとおり、これは新しい実装で改善される(つまり、ステップ内で割り込みシグナルが正しく処理される)と考えていますが、シナリオ全体を適切に処理するには、まだいくつかの更新が必要です: 1) シャットダウンフックを提供すること、2) それをワーカー側で登録する方法を提供することです。

参考までに、マネージャー側でのグレースフルシャットダウンをサポートするための更新をいくつか導入しました(#4965、[#4023](https://github.com/spring-projects/spring-batch/issues/4023)、[#5028](https://github.com/spring-projects/spring-batch/issues/5028) を参照)。Spring Batch が提供するジョブ実行のシャットダウンフックを登録して、ジョブ実行をグレースフルに停止できるようになりました。ただし、リモートパーティショニング/チャンキングの構成では、ワーカー側で実行されているジョブ実行がないため、ステップ実行のシャットダウンフックが必要です。これは、次のブランチで私が実験している内容です: https://github.com/spring-projects/spring-batch/commit/8c51363c1636098167da92d95c42e0335997d946 。これは、`ChunkOrientedStep` によってすでに実装されている新しい `StoppableStep` インターフェースに依存しています。未解決の点: そのシャットダウンフックを登録する最適なタイミング/場所はどこでしょうか?

あなたのサンプルを Spring Batch 6 に更新する時間はまだ取れていませんが、さらに進展があればここにコメントを追加します。それまでの間、あなたの側でも試していただけると幸いです。


### コメント 5 by fmbenhassine (2026-11-02)

> あなたのサンプルを Spring Batch 6 に更新する時間はまだ取れていませんが、さらに進展があればここにコメントを追加します。

新しいチャンク指向の実装を使用して、JMS ワーカーのサンプルを Spring Batch 6 に更新しました。元の無限ループは再発しませんでしたが、シャットダウン時にワーカーステップが `STOPPED` ではなく `FAILED` として保存される問題は残っていました。

その残っていた問題は、cacd319e で修正されました。シャットダウンによって並行処理が割り込まれると、ステップは現在のチャンクをロールバックし、未完了の処理タスクをキャンセルして、`STOPPED` として終了するようになりました。それを囲むフローも `STOPPED` として終了します。
