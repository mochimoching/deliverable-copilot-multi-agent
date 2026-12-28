*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 12:04:24に生成されました。*

# 著作権表示とライセンス表示をルートの NOTICE ファイルと LICENSE ファイルに集約

## 課題概要

[#5707](https://github.com/spring-projects/spring-batch/issues/5707) は、Spring Batch の著作権表示とライセンス表示を、リポジトリのルートに置く `NOTICE` と `LICENSE` に集約する課題です。ラベルは `type: task` と `in: build` で、機能追加やバグ修正ではなく、ソースコードと配布物の整備にあたります。確認できた範囲では、ジョブの動作や API に関わる変更はなく、利用者側でコードや設定を直す必要は見当たりません。関係するのは、主に OSS ライセンスを確認する作業です。

issue には本文がないため、以下の内容はタイトルと、対応コミット [a1425d1c1928](https://github.com/spring-projects/spring-batch/commit/a1425d1c192813e81467985a55d008e9712eae88) の diff から読み取ったものです。なお、入力の diff は 50,000 文字で切り詰められており、変更の全体は確認できていません。

これまでは、`BatchStatus` や `ExitStatus` などの各ソースファイルの先頭に、著作権の年と Apache License 2.0 の定型文が書かれていました。`CONTRIBUTING.md` では、ファイルを変更したら年の範囲を確認し、必要に応じて更新することも求めていました。

**補足**

- **`LICENSE` と `NOTICE`**: `LICENSE` はライセンス条文そのもの、`NOTICE` は製品名や著作権者などの帰属表示を記載するファイルです。
- **`META-INF`**: jar 内でマニフェストなどのメタ情報を置くディレクトリです。ライセンス関連のファイルもここに置くのが一般的です。
- **jar の種類**: バイナリ jar は依存関係に追加して実行時に使う通常の jar、sources jar と javadoc jar は IDE などでソースや API 文書を参照するための jar です。

変更前後の違いは次のとおりです。

| 項目 | 変更前 | 変更後 |
|---|---|---|
| ソースのヘッダー | 年とライセンスの定型文を含む長いコメント | `NOTICE` と `LICENSE` を参照する短いコメント |
| 年の更新 | ファイル変更時に確認し、必要なら更新 | 不要（ヘッダーに年も作者も含まない） |
| ルートのファイル | `LICENSE.txt` | `LICENSE` と `NOTICE` |
| jar への同梱 | diff からは不明 | バイナリ、sources、javadoc の各 jar の `META-INF` に同梱 |

## 原因

不具合ではないため、ここでは変更の背景を記載します。

前述の運用を変えた動機は、issue に明記されていません。ただし、変更後の `CONTRIBUTING.md` は新しいヘッダーについて「年も作者も含まないため、後でファイルを変更しても更新するものがない」と説明しています。このことから、ヘッダーの保守作業を減らす狙いがあったと推測されます。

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

diff で確認できる対象は `spring-batch-core` の Java ファイル（`BatchConstants`、`BatchStatus`、`Entity`、`ExitStatus`、`SpringBatchVersion`、`AfterChunk`、`AfterChunkError`、`AfterJob`、`AfterProcess`、`AfterRead`、`JobRegistry` など）で、変更はいずれもヘッダーコメントだけです。

また、もともとヘッダーがなかった `annotation` パッケージの `package-info.java` には、同じヘッダーを新規追加しました。

### 3. jar への同梱

`pom.xml` を変更し、`LICENSE` と `NOTICE` を各 jar の `META-INF` に入れるようにしました。jar の種類によって方法が異なります。

- **バイナリ jar と sources jar**: `resources` の設定に、ルートの2ファイルを `META-INF` へ配置する指定を追加しました。
- **javadoc jar**: `maven-antrun-plugin`（Maven のビルド中に Ant のタスクを実行するプラグイン）を使い、`package` フェーズで作成済みの jar に2ファイルを追加します。`pom.xml` のコメントによると、javadoc プラグインではこの追加ができないためです。

### 4. 貢献者向け文書の更新

`CONTRIBUTING.md` のヘッダーの案内を新しい定型文に差し替え、年の更新手順を削除しました。

### 利用者への影響

- **バッチ処理**: 確認できた範囲では、Java ファイルの変更はヘッダーコメントだけです。ジョブの動作や API に関わる変更は見当たりません。ただし、diff の切り詰め以降にあるファイルは未確認です。
- **ライセンスの確認**: 変更後の jar では、`META-INF/LICENSE` と `META-INF/NOTICE` を見れば、リポジトリを開かずに表示内容を確認できます。
- **`LICENSE.txt` への参照の見直し**: 社内の OSS 一覧やライセンス収集スクリプトに、`LICENSE.txt` への URL やファイル名の指定がないかを検索し、あれば `LICENSE` に直してください。
- **Spring Batch への貢献**: 新しいソースファイルには短いヘッダーを付けます。年の更新は不要です。
- **対象バージョン**: マイルストーンは 6.1.1 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x へのバックポートが実施されたかどうかは入力からは確認できません。
