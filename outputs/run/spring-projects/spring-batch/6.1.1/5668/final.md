*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:44:32に生成されました。*

# 「Unit Testing」の章タイトルが内容と一致していない

## 課題概要

Spring Batch リファレンスの [Unit Testing](https://docs.spring.io/spring-batch/reference/testing.html) の章について、タイトルが内容と合っていないという指摘です。見出しと用語を見直すドキュメントのみの改善であり、Spring Batch の動作や API は変わりません。

この章の大部分は、ジョブの `ApplicationContext` をロードして、ジョブやステップを実行するテストを扱っています。5つのセクションのうち、`new` でオブジェクトを生成し、Spring を使わないテストを示しているのは「Mocking Domain Objects」だけです。

一方、Spring Framework のリファレンスでは、単体テストと統合テストを次のように区別しています。

| Spring Framework での区分 | テストの内容 | Spring Batch の章で該当するもの |
|---|---|---|
| [Unit Testing](https://docs.spring.io/spring-framework/reference/testing/unit.html) | Spring などのコンテナを使わず、`new` で生成したオブジェクトをテストする | 「Mocking Domain Objects」 |
| [Integration Testing](https://docs.spring.io/spring-framework/reference/testing/integration.html) | Spring TestContext Framework を通じて `ApplicationContext` をロードし、テストする | 「Creating a Unit Test Class」など、章の大部分 |

**Spring TestContext Framework とは**: テスト用に `ApplicationContext` をロードし、テストクラスから利用できるようにする Spring の仕組みです。Spring Batch の章で使われる `@SpringJUnitConfig` も、この仕組みを利用するためのアノテーションです。

両方のリファレンスを読む人にとっては、同じ「単体テスト」が異なる範囲を指すことになります。たとえば「Creating a Unit Test Class」の手順に従うと、ジョブ設定全体をロードするテストができますが、これは Spring Framework の用語では統合テストです。

Spring Batch のドキュメント内でも、表記が揃っていません。

| 箇所 | 表記 |
|---|---|
| ファイル名 | `testing.adoc` |
| ページのアンカー | `testing` |
| [インデックスページ](https://docs.spring.io/spring-batch/reference/index.html)のリンク | Unit and Integration Testing |
| ページタイトルとナビゲーション | Unit Testing |

## 原因

この章の中心は `ApplicationContext` をロードするテストなのに、タイトルは「Unit Testing」のままでした。Spring Framework のリファレンスでは、こうしたテストを統合テストと呼びます。

このタイトルは 1.x のリファレンスから使われています。起票者は、JUnit で書かれたテストをすべて「単体テスト」と呼んだことが由来だと推測しています。根拠として、当時の End To End Testing セクションが、ジョブを実行してデータベースを確認するテストを「the following unit test code」（以下の単体テストコード）と紹介していたことを挙げています。

## 対応方針

[PR [#5669](https://github.com/spring-projects/spring-batch/issues/5669)](https://github.com/spring-projects/spring-batch/pull/5669) の diff では、`spring-batch-docs/modules/ROOT/pages/testing.adoc` の次の4か所を変更しています。

| 対象 | 変更前 | 変更後 |
|---|---|---|
| 章タイトル | `Unit Testing` | `Testing` |
| セクションタイトル | `Creating a Unit Test Class` | `Creating a Test Class` |
| 上記セクションの本文 | `For the unit test to run a batch job` | `For a test to run a batch job` |
| リスナーのテスト例を紹介する本文（誤記の修正。issue 本文には記載なし） | `the listener's in the preceding example` | `the listener in the preceding example` |

その他の「unit test」という表記は変更していません。起票者は、導入部では一般的な意味で、「Mocking Domain Objects」では Spring Framework と同じ意味で使われているため、そのままで問題ないとしています。

### issue 本文と diff の比較

issue の変更案3点はすべて diff に反映されており、矛盾はありません。補足すべき点は次のとおりです。

- **章タイトル**: issue では `Testing` と `Unit and Integration Testing` の2案が示され、diff では `Testing` が採用されています。
- **アンカー**: メンテナーはパッチリリースでアンカーを更新しても問題ないと回答していますが、diff では変更案どおり `creatingUnitTestClass` を維持しています。
- **リリース時期**: 起票者は、ナビゲーションに表示されるタイトルが変わるため、6.0.x のパッチリリースよりも 6.1 または 7.0 での対応を提案しました。メンテナーは 6.1.1 での対応とすると回答しました。issue は 6.1.1 のマイルストーンでクローズ済みです。

### 利用者への影響

バッチの実装や設定、実行結果には影響せず、この変更のためにアップグレード時に必要となる作業もありません。ページの URL と `creatingUnitTestClass` アンカーは維持されるため、既存のリンクも引き続き使えます。社内資料などで章名やセクション名を引用している場合は、新しい名称との違いに注意してください。`@SpringJUnitConfig` で `ApplicationContext` をロードする既存のテストは、修正せずそのまま使えます。Spring Framework の区分に合わせるなら、このようなテストは統合テスト、`new` で生成したオブジェクトだけを使うテストは単体テストと呼び分けられます。
