*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:59:23に生成されました）*

# 非同期処理APIをspring-batch-coreに移動

**Issue番号**: #5185
**状態**: closed | **作成者**: KMGeon | **作成日**: 2025-12-27
**ラベル**: in: core, type: enhancement, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5185

## 内容

こんにちは。Spring Batch 6.0で追加された新しいLocal Chunking機能について学んでいるのですが、この機能がなぜ`spring-batch-core`ではなく`spring-batch-integration`に配置されているのか気になっています。

## Integrationの定義

[[Spring Batch Integrationのドキュメント](https://docs.spring.io/spring-batch/reference/spring-batch-integration.html)]によると、次のように書かれています。

> 「Spring Batchの多くのユーザーは、Spring Batchの範囲外ではあるものの、Spring Integrationを使用することで効率的かつ簡潔に実装できる要件に遭遇することがあります。」

言い換えると、`spring-batch-integration`モジュールは、Spring Integration(外部メッセージングシステム)を活用して、Spring Batchの範囲外の要件を実装することを目的としています。

このモジュールの主な機能は次のとおりです。
* **Remote Chunking**: メッセージキュー(RabbitMQ、Kafkaなど)を介して、チャンク処理をリモートワーカーに委譲する
* **Remote Partitioning**: 外部ノード上でパーティションを実行する
* **Spring Integrationとの統合**: メッセージベースのJob実行、イベント処理など

これらはすべて、外部システム(メッセージブローカー、リモートノード)との統合を扱うものです。

## Local Chunkingの特徴

Local Chunkingは[[#5021](https://github.com/spring-projects/spring-batch/issues/5021)]で導入されました。

> 「アイデアとしては、`ChunkMessageChannelItemWriter`に似たアイテムライターを導入しますが、チャンクリクエストをネットワーク経由でリモートワーカーに送信する代わりに、タスクエグゼキューターのローカルワーカースレッドに送信するというものです。」

主な特徴:
* 単一のJVM内で動作する
* `TaskExecutor`(スレッドプール)を使用して、チャンクをローカルワーカースレッドに委譲する
* 外部システム(メッセージブローカー、リモートノード)への依存がない
* `TaskExecutor`はSpring Frameworkの基本的なコンポーネントであり、Spring Integrationとは無関係である

## 質問

Local Chunkingは:
* 外部システムとの統合を必要としない
* Spring Integrationへの依存関係がない
* `TaskExecutor`のみを使用しており、これは`spring-batch-core`でもMulti-threaded Stepなどですでに使用されている

**では、なぜこの機能は`spring-batch-core`ではなく`spring-batch-integration`に配置されているのでしょうか？**

[[#4955](https://github.com/spring-projects/spring-batch/issues/4955)]で導入されたアイテムレベルの並行処理(`ChunkOrientedStep`の`processChunkConcurrently`)は`spring-batch-core`にありますが、同様に`TaskExecutor`のみを使用するLocal Chunking(チャンクレベルの並行処理)は`spring-batch-integration`にあります。これは一貫性がないように思えます。

この設計判断の背景を理解することは、Spring Batchを理解するうえで非常に役立ちます。

よろしくお願いします！

## コメント

### コメント 1 by fmbenhassine (2026-01-13)

素晴らしい質問です！

非同期処理API(つまり`AsyncItemProcessor`と`AsyncItemWriter`)も、Spring Integrationとは関係がないにもかかわらず、integrationモジュールにあることにお気づきでしょうか？

フレームワークに組み込まれた機能(`ChunkOrientedStep`の`processChunkConcurrently`)と、ユーザーがフレームワークの動作をカスタマイズするために使用できるAPIとの間には違いがあります。

ローカルチャンキングを導入したとき、私はすべての非同期処理APIを同じモジュールにまとめて配置したいと考えました(組み込みの並行処理機能(つまり`ChunkOrientedStep`の`processChunkConcurrently`)は`core`モジュールにあるのですが)。`spring-batch-integration`というモジュール名はSpring Integrationを指しているように見えるかもしれませんが、私は、Spring Integration専用のサポートというよりも、一般的な統合パターンに関するものだと考えています。このニュアンスの違いがわかりますか？微妙な違いであることは承知しています。

v6に取り組んでいたとき、私はこの点について考え、2つの選択肢がありました。

1. `AsyncItemProcessor`と`AsyncItemWriter`を`core`モジュールに移動し、ローカルチャンキングも`core`モジュールに導入する
2. または、`AsyncItemProcessor`と`AsyncItemWriter`を`integration`モジュールに残し、ローカルチャンキングも(他の非同期処理APIと並べて)`integration`モジュールに導入する

私は選択肢2を採用しましたが、おそらく選択肢1を採用すべきでした。

> この設計判断の背景を理解することは、Spring Batchを理解するうえで非常に役立ちます。

これで少しは明確になったでしょうか？

### コメント 2 by fmbenhassine (2026-05-06)

選択肢1を検討するため、これを再オープンします。

ユーザーは、`spring-batch-integration`(およびそのすべての推移的依存関係)に依存することなく、ローカルチャンキングや非同期のプロセッサー/ライターを使用したい場合があります。変更内容は、2つのモジュール間でインターフェース/クラスを移動することになります(機能への影響はなく、import文が変わるだけです。ただし、これらの機能がintegrationモジュールのAPIを使用している場合を除きます)。

### コメント 3 by won-seoop (2026-05-30)

もしよろしければ、この課題に取り組みたいと思います。

これまでの議論に基づき、まず`spring-batch-integration`から`spring-batch-core`へ移動する必要があるクラスを調査し、その後、動作を変更せずにAPIを移動する、対象を絞ったPRを準備できます。

また、必要に応じて、影響を受けるテスト、サンプル、ドキュメントも更新できます。

### コメント 4 by fmbenhassine (2026-05-30)

@won-seoop プロジェクトへのコントリビュートを歓迎します！協力の申し出をありがとうございます。

### コメント 5 by won-seoop (2026-06-01)

この課題に対するPR [#5409](https://github.com/spring-projects/spring-batch/issues/5409) を作成しました: https://github.com/spring-projects/spring-batch/pull/5409

### コメント 6 by dtrbi (2026-06-03)

この課題を6.0.4にねじ込んでもらえる可能性はありますか？  🥺
