*（このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日 19:12:29に生成されました）*

# リトライなしのスキャンモードにおける誤解を招くログ

**Issue番号**: #5527
**状態**: closed | **作成者**: se-meiser | **作成日**: 2026-09-07
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5527

## 内容

**バグの説明**

アプリケーションがアイテムをスキップするための制御フローとして専用の例外を使用する場合、その例外は設定されたスキップポリシーによって受け入れられ、`SkipListener`はちょうど1回だけ呼び出されます。ジョブは正常に完了します。

非推奨の`TaskletStep`/`FaultTolerantChunkProcessor`のパスと、現在の`ChunkOrientedStep`のパスでは、ログ出力が異なります。

- 非推奨のパスでは、対応するスキャンへの遷移を例外引数なしで`DEBUG`レベルで記録します。これは通常の本番環境のログ設定では実質的に見えません。
- `ChunkOrientedStep`では、同じ想定内の制御フローの遷移を`INFO`レベルで記録し、`RetryException`を添付します。

  ```java
  if (this.faultTolerant && exception instanceof RetryException retryException
          && this.skipPolicy.shouldSkip(retryException.getCause(), -1)) {
      logger.info("Retry exhausted, entering scan mode for next transaction", retryException);
      // ...
  }
  ```

- ロールバックのパスでも、無条件に`ERROR`が記録されます。

  ```java
  catch (Exception e) {
      logger.error("Rolling back chunk transaction", e);
      status.setRollbackOnly();
      // ...
  }
  ```

`.retryable(...)`の例外が設定されていない場合、`Retry exhausted`という文言は誤解を招きます。この場合、デフォルトのリトライポリシーはリトライを0回実行します。このメッセージが意味するのは、書き込みが失敗し、スキップポリシーがその例外を受け入れたということだけです。ロールバックもスキップ/スキャンのフローにおける想定内の部分であり、アプリケーションの障害ではありません。

**環境**

- Spring Batch: `6.0.5`
- Spring Boot: `4.1.1`
- Java: `17+`（添付のプロジェクトはJava `25`で実行しました）
- ビルドツール: Maven `3+`
- データベース: なし。再現プログラムは`ResourcelessJobRepository`と`ResourcelessTransactionManager`を使用します
- ロギング: SLF4JとLogbackを使用するSpring Boot starter logging
- オペレーティングシステム: macOS（この動作はOS固有のものではないと考えられます）

**再現手順**

1. 添付のZIPをダウンロードして展開します。
2. 展開したプロジェクトのディレクトリに移動します。
3. 次を実行します。

   ```shell
   mvn clean spring-boot:run -Dspring-boot.run.arguments=--spring.main.web-application-type=none
   ```

4. `taskletJob`と`chunkOrientedJob`の両方のログを確認します。

このアプリケーションは、1つのアイテムに対して`DeliberateSkipException`をスローするライターを設定し、その例外をスキップ可能として設定しており、リトライ可能な例外は一切設定していません。`SkipListener`はアプリケーションレベルのスキップメッセージを1件記録し、両方のジョブは`COMPLETED`で終了します。

`chunkOrientedJob`の出力には、次と同等のメッセージが含まれます。

```text
INFO  ... ChunkOrientedStep - Retry exhausted, entering scan mode for next transaction
      org.springframework.core.retry.RetryException: Retry policy for operation 'Retryable write operation' exhausted; aborting execution
ERROR ... ChunkOrientedStep - Rolling back chunk transaction
      org.springframework.core.retry.RetryException: Retry policy for operation 'Retryable write operation' exhausted; aborting execution
INFO  ... ChunkOrientedStep - Rollback complete, scan will execute in next transaction
INFO  ... ChunkOrientedStep - Executing scan in new transaction after rollback
```

`taskletJob`は非推奨のチャンクビルダーのオーバーロードを使用しており、同じ`INFO`メッセージや例外のスタックトレースを出力せずに、対応するスキャンへの遷移を行います。

**期待される動作**

リトライが設定されておらず、ジョブが正常に完了する場合、想定内のスキップ/スキャンへの遷移で、例外のスタックトレースを伴う誤解を招く`INFO`および`ERROR`メッセージを出力すべきではありません。診断ログは、これがリトライの枯渇やアプリケーションの障害ではなく、受け入れられたスキップと想定内のロールバックであることを反映すべきです。

特に、次の点が挙げられます。

- リトライ可能な例外が設定されていない場合、スキャンへの遷移を`Retry exhausted`と表現すべきではありません。
- スキップポリシーによって受け入れられた例外は、想定内のスキップ/スキャンアルゴリズムの一環としてチャンクトランザクションがロールバックされるというだけの理由で、無条件の`ERROR`ログを出力すべきではありません。
- この診断ログは従来の`FaultTolerantChunkProcessor`のパスとは異なっており、Spring Batch 6のリファレンスドキュメントにもマイグレーションガイドにも記載されていません。
- 想定内のスキップ/スキャンへの遷移は、内部の`RetryException`を含めずに適切な低いレベルで記録するか、受け入れられたスキップと想定内のトランザクションのロールバックを正確に説明する文言を使用すべきです。

ジョブは、この再現プログラムと同様に、引き続き`SkipListener`を1回呼び出し、正常に完了する必要があります。

**最小限の完全な再現サンプル**

添付のZIPには、完全なMaven Spring Bootアプリケーションが含まれています。内容は次のとおりです。

- `spring-boot-starter-batch`を含み、Spring Bootの依存関係管理によってSpring Batch `6.0.5`が解決される`pom.xml`。
- 両方の実行パスを含む`src/main/java/com/example/batch/SkipLoggingReproducerApplication.java`。
- `ResourcelessJobRepository`を使用した、インメモリでデータベース不要の構成。
- 1つのアイテムに対して専用の例外をスローするライター。
- アイテムが正常にスキップされることを示すスキップポリシーと`SkipListener`。

このプロジェクトは次のコマンドで検証しました。

```shell
mvn clean verify
```

両方のジョブはステータス`COMPLETED`で完了します。この課題はジョブの失敗ではなく、想定内のスキップ/スキャンへの遷移中における、誤解を招く一貫性のないログ出力です。

[spring-batch-skip-logging-reproducer.zip](https://github.com/user-attachments/files/31918730/spring-batch-skip-logging-reproducer.zip)

## コメント

### コメント 1 by seanxuu (2026-09-09)

この課題に取り組みたいと思います。

リトライ不可の例外に対するスキップ/スキャンのパスを再現し、期待されるログレベルとメッセージに焦点を絞ったアサーションを追加し、正常なスキップの動作と`SkipListener`の1回だけの呼び出しは変更せずに維持する予定です。その後、誤解を招く診断ログのみを調整し、関連するSpring Batchのテストとプロジェクトのビルドを実行します。

この課題には現在、担当者、コントリビューターによる担当表明、リンクされたPR、コミット、ブランチ、タイムライン上の重複を示すシグナルはありません。進める前に、この方向性がプロジェクトに合っているかどうかをお知らせください。

### コメント 2 by seanxuu (2026-09-09)

この課題に対するドラフトPR [#5530](https://github.com/spring-projects/spring-batch/issues/5530) を作成しました: https://github.com/spring-projects/spring-batch/pull/5530

想定内のスキップ/スキャンのロールバックのログを`DEBUG`に絞り込み、誤解を招くリトライ枯渇のメッセージを置き換え、出力されるログイベントに対するリグレッションアサーションを追加しています。

### コメント 3 by fmbenhassine (2026-09-30)

これは妥当な課題です。ご報告ありがとうございます！

確かにv5との違いがあります。フレームワークのその部分のログレベルは見直すべきだと考えています。

次のリリースで修正する予定です。
