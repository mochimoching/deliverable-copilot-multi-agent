## 課題概要

[#5707](https://github.com/spring-projects/spring-batch/issues/5707) は、Spring Batch の著作権表示とライセンス表示を、リポジトリのルートに置く `NOTICE` と `LICENSE` に集約する課題です。ラベルは `type: task` と `in: build` で、機能追加やバグ修正ではなく、ソースコードと配布物の整備にあたります。

issue には本文がないため、以下の内容はタイトルと、対応コミット [a1425d1c1928](https://github.com/spring-projects/spring-batch/commit/a1425d1c192813e81467985a55d008e9712eae88) の diff から読み取ったものです。なお、入力の diff は 50,000 文字で切り詰められており、変更の全体は確認できていません。

これまでは、`BatchStatus` や `ExitStatus` などの各ソースファイルの先頭に、著作権の年と Apache License 2.0 の定型文が書かれていました。`CONTRIBUTING.md` では、ファイルを変更したら年の範囲を確認し、必要に応じて更新することも求めていました。

**補足**

- **`LICENSE` と `NOTICE`**: `LICENSE` はライセンス条文そのもの、`NOTICE` は製品名や著作権者などの帰属表示を記載するファイルです。
- **`META-INF`**: jar 内でマニフェストなどのメタ情報を置くディレクトリです。ライセンス関連のファイルもここに置くのが一般的です。

変更前後の違いは次のとおりです。

| 項目 | 変更前 | 変更後 |
|---|---|---|
| ソースのヘッダー | 年とライセンスの定型文を含む長いコメント | `NOTICE` と `LICENSE` を参照する短いコメント |
| 年の更新 | ファイル変更時に確認し、必要なら更新 | 不要（ヘッダーに年も作者も含まない） |
| ルートのファイル | `LICENSE.txt` | `LICENSE` と `NOTICE` |
| jar への同梱 | diff からは不明 | バイナリ、sources、javadoc の各 jar の `META-INF` に同梱 |

## 原因

不具合ではないため、ここでは変更の背景を記載します。

diff から確認できるのは、著作権とライセンスの表示が個々のソースファイルに分散し、ファイルを変更するたびに年の確認が必要な運用だったことです。

集約の動機は issue に明記されていません。ただし、変更後の `CONTRIBUTING.md` は新しいヘッダーについて「年も作者も含まないため、後でファイルを変更しても更新するものがない」と説明しています。このことから、ヘッダーの保守作業を減らす狙いがあったと推測されます。

## 対応方針

### 1. ルートファイルの整備

- `LICENSE.txt` を `LICENSE` に改名しました。内容は変わっていません。
- `NOTICE` を新規追加しました。「Copyright 2007-present the original author or authors.」という著作権表示と、Apache License 2.0 の本文が `LICENSE` にある旨を記載しています。
- `README.md` のライセンスの節に、`LICENSE` へのリンクを追加しました。

### 2. ソースヘッダーの簡素化

Java ファイルのヘッダーを、次の定型文に置き換えました。

```java
/*
 * Copyright and licensing information for this source code can be found in
 * the NOTICE and LICENSE files distributed with this project.
 */
```

diff で確認できる対象は `spring-batch-core` のファイルです。

- **コアのクラス**: `BatchConstants`、`BatchStatus`、`Entity`、`ExitStatus`、`SpringBatchVersion` など
- **リスナー用アノテーション**: `AfterChunk`、`AfterChunkError`、`AfterJob`、`AfterProcess`、`AfterRead` など
- **設定関連**: `JobRegistry`、`StepRegistry` など

また、もともとヘッダーがなかった `annotation` パッケージの `package-info.java` には、同じヘッダーを新規追加しました。

### 3. jar への同梱

`pom.xml` を変更し、`LICENSE` と `NOTICE` を各 jar の `META-INF` に入れるようにしました。jar の種類によって方法が異なります。

- **バイナリ jar と sources jar**: `resources` の設定に、ルートの2ファイルを `META-INF` へ配置する指定を追加しました。
- **javadoc jar**: `maven-antrun-plugin`（3.1.0）を使い、`package` フェーズで作成済みの jar に2ファイルを追加します。`pom.xml` のコメントによると、javadoc プラグインではこの追加ができないためです。javadoc jar がないモジュール（parent、bom、samples、docs）では何もしません。

```plantuml
@startuml
left to right direction
rectangle "ルートの\nLICENSE / NOTICE" as root
rectangle "pom.xml の resources" as res
rectangle "maven-antrun-plugin\n(package フェーズ)" as ant
rectangle "バイナリ jar\nMETA-INF" as bin
rectangle "sources jar\nMETA-INF" as src
rectangle "javadoc jar\nMETA-INF" as doc

root --> res
root --> ant
res --> bin
res --> src
ant --> doc
@enduml
```

### 4. 貢献者向け文書の更新

`CONTRIBUTING.md` のヘッダーの案内を新しい定型文に差し替え、年の更新手順を削除しました。

### 利用者への影響

- **バッチ処理**: 確認できた範囲では、Java ファイルの変更はヘッダーコメントだけです。ジョブの動作や API に関わる変更は見当たりません。ただし、diff の切り詰め以降にあるファイルは未確認です。
- **ライセンスの確認**: 業務で OSS のライセンスを確認する場合、変更後の jar では `META-INF` の `LICENSE` と `NOTICE` を参照できます。リポジトリの `LICENSE.txt` を直接参照しているリンクやツールがあれば、改名に合わせた見直しが必要になる可能性があります。
- **Spring Batch への貢献**: 新しいソースファイルには短いヘッダーを付けます。年の更新は不要です。
- **対象バージョン**: マイルストーンは 6.1.1 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x へのバックポートが実施されたかどうかは入力からは確認できません。

### issue と diff の整合性

タイトルの「ルートの `NOTICE` と `LICENSE` への集約」と diff の内容は一致しており、確認できる範囲に齟齬はありません。jar への同梱と `CONTRIBUTING.md` の更新はタイトルからは読み取れず、diff でのみ確認できる内容です。
