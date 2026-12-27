*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:13:51に生成されました。*

# ドキュメントの要望: SPIという略語が最初に登場する箇所で正式名称を記載する

## 課題概要

Spring Batchリファレンスの[Partitioningの節](https://docs.spring.io/spring-batch/reference/scalability.html#partitioning)で、「SPI」という略語が正式名称の説明なしに使われており、何の略かわからないという指摘です（[#5538](https://github.com/spring-projects/spring-batch/issues/5538)）。issueの作成者は、この節がSPIの最初の登場箇所だとして、ここに正式名称を記載するよう要望しています。

**SPI（Service Provider Interface）とは**: 一般に、フレームワークの利用者やベンダーが実装を提供し、機能を差し替えたり拡張したりするためのインターフェースを指します。主に「呼び出して使う」APIに対し、SPIは「実装して組み込む」ためのものです。

該当の節は、`Step`の実行を分割（パーティショニング）し、リモートで実行するための仕組みを説明しています。つまり、分割のしかたやリモートでの実行方法は、用意された実装を使うほか、自分で実装したクラスに差し替えることもできる、という意味です。

**業務への影響**: ドキュメントの文言だけの改善で、APIや実行時の動作は変わりません。この変更を理由とする、アップグレード時のコード修正や設定変更は不要です。

## 原因

節の冒頭の文が、正式名称を添えずに「an SPI」とだけ書いていたためです。

## 対応方針

[PR [#5551](https://github.com/spring-projects/spring-batch/issues/5551)](https://github.com/spring-projects/spring-batch/pull/5551)で、リファレンスの原稿である`scalability.adoc`のPartitioningの節を修正し、略語に正式名称を併記しました。変更はこの1文だけです。

| | 文言（該当部分） |
|---|---|
| 変更前 | Spring Batch also provides **an SPI** for partitioning a `Step` execution and executing it remotely. |
| 変更後 | Spring Batch also provides **a Service Provider Interface (SPI)** for partitioning a `Step` execution and executing it remotely. |

（太字は変更箇所を示すため、この要約で付けたものです）

追加されたのは正式名称だけです。SPIの意味や`Partitioner`の説明は、この変更では加えられていません。
