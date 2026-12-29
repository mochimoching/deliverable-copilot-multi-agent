*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 23:37:26に生成されました）*

# Apache Derbyの引退に伴いDerbyサポートを非推奨化

**Issue番号**: #5254
**状態**: closed | **作成者**: marschall | **作成日**: 2026-02-01
**ラベル**: type: task, in: core, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5254

## 内容

[Apache Derbyプロジェクトサイト](https://db.apache.org/derby/)より

> 2025-10-10、Derbyの開発者は投票により、プロジェクトを引退させ読み取り専用の状態にすることを決定しました。Derbyの開発とバグ修正は終了しました。今後リリースが公開されることはありません。DerbyのWebサイトとwikiは現状のまま凍結されています。DerbyのJIRA課題は現在読み取り専用であり、新しいバグを登録することはできません。ユーザー向けおよび開発者向けのメーリングリストは無効化されており、アーカイブを通じてのみアクセスできます。

Apache Derbyの最後のリリースは2023年11月14日でした。おそらく、まずDerbyサポートを非推奨にし、その後削除するべきでしょう。

Spring FrameworkとSpring Bootはサポートを削除する予定です

- https://github.com/spring-projects/spring-framework/issues/36042
- https://github.com/spring-projects/spring-boot/issues/48567

## コメント

### コメント 1 by fmbenhassine (2026-02-04)

ご報告ありがとうございます。はい、6.1でDerbyサポートを削除予定として非推奨にし、v7.0での削除を予定します。
