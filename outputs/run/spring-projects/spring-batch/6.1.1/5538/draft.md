## 課題概要

Spring Batchリファレンスの[Partitioningの節](https://docs.spring.io/spring-batch/reference/scalability.html#partitioning)で、「SPI」という略語が正式名称の説明なしに使われており、何の略かわからないという指摘です（[#5538](https://github.com/spring-projects/spring-batch/issues/5538)）。issueの作成者は、この節がSPIの最初の登場箇所だとして、ここに正式名称を記載するよう要望しています。

**SPI（Service Provider Interface）とは**: 一般に、フレームワークの利用者やベンダーが実装を提供し、機能を差し替えたり拡張したりするためのインターフェースを指します。主に「呼び出して使う」APIに対し、SPIは「実装して組み込む」ためのものです。

該当の節は、`Step`の実行を分割（パーティショニング）し、リモートで実行するための仕組みを説明しています。SPIの意味がわかると、Spring Batchがこの仕組みを、実装を組み込める拡張ポイントとして提供していることを読み取りやすくなります。

なお、issueには「ステップ実行をパーティションに分割するために実装する`Partitioner` SPIを指す」という説明も載っていますが、これは作成者が引用したAIの回答であり、Spring Batchの公式な説明として示されたものではありません。

**業務への影響**: ドキュメントの文言だけの改善で、APIや実行時の動作は変わりません。この変更を理由とする、アップグレード時のコード修正や設定変更は不要です。

## 原因

リファレンスのPartitioningの節の冒頭で、正式名称を示さずに「SPI」という略語だけを使っていたためです。

## 対応方針

[PR #5551](https://github.com/spring-projects/spring-batch/pull/5551)で、リファレンスの原稿である`scalability.adoc`のPartitioningの節を修正し、略語に正式名称を併記しました。変更はこの1文だけです。

| | 文言（該当部分） |
|---|---|
| 変更前 | Spring Batch also provides **an SPI** for partitioning a `Step` execution and executing it remotely. |
| 変更後 | Spring Batch also provides **a Service Provider Interface (SPI)** for partitioning a `Step` execution and executing it remotely. |

（太字は変更箇所を示すため、この要約で付けたものです）

正式名称の記載を求めるissueの要望とdiffの内容に齟齬はありません。ただし、追加されたのは正式名称だけで、SPIの意味や`Partitioner`についての説明は加えられていません。
