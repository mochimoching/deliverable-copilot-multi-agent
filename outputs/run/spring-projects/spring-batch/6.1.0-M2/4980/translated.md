*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 21:54:48に生成されました）*

# MongoDBジョブリポジトリにカスタムコレクションプレフィックスのサポートを追加

**Issue番号**: #4980
**状態**: closed | **作成者**: gyuyeol | **作成日**: 2025-09-22
**ラベル**: type: feature, in: core
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4980

## 内容

**期待される動作**

ジョブリポジトリが使用するMongoDBコレクションのプレフィックスを指定できるように、`EnableMongoJobRepository`は`collectionPrefix`を受け付けるべきです。

**現在の動作**

現時点では、この機能は存在しません。この機能を追加すれば、`EnableJdbcJobRepository`の既存の`tablePrefix`オプションに倣ったものとなり、複数アプリケーションのサポート、環境の分離、および基盤となるコレクションの管理の容易化が可能になります。

**コンテキスト**

`MongoJobRepositoryFactoryBean`といくつかのDAOクラスを変更することで、回避策を実装することは可能です。しかし、この機能は組み込みの機能として提供されることが望ましいです。

## コメント

### コメント 1 by SHINMH (2025-09-29)

こんにちは。この課題に取り組むことに興味があります。担当してもよろしいでしょうか？

### コメント 2 by fmbenhassine (2025-09-30)

@SHINMH もちろんです。協力のお申し出をありがとうございます！

コントリビューションを歓迎します。
