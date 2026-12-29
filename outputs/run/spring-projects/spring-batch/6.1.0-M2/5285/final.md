*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 01:46:50に生成されました。*

# BatchStatus.isLessThanOrEqualToの不正確なJavaDoc

## 課題概要

`BatchStatus.isLessThanOrEqualTo(BatchStatus other)` のJavaDocの説明が、実際の判定内容とずれていたという報告です（[#5285](https://github.com/spring-projects/spring-batch/issues/5285)）。

`BatchStatus` は、ジョブやステップの実行状態を表すenumです。`isLessThanOrEqualTo` は、自身のステータスが引数 `other` 「以下」かどうかを判定しますが、JavaDocの `@return` には「`other` より小さい場合に `true`」としか書かれていませんでした。大小はenumの宣言順で決まり、`COMPLETED` < `STARTING` < `STARTED` < `STOPPING` < `STOPPED` < `FAILED` < `ABANDONED` < `UNKNOWN` の順です。

ずれが生じるのは、2つのステータスが等しい場合だけです。修正前のJavaDocでは `false` が返るように読めますが、実際には `true` が返ります。

**業務への影響**: 修正されたのはJavaDocだけで、メソッドの動作は変わりません。この変更のためにアップグレード時にコードを直したり、動作の差分を確認したりする必要はありません。ただし、修正前のJavaDocを根拠に「等しい場合は `false` が返る」と想定したコードがあれば、その想定は以前から実際の動作と異なるため、見直しをおすすめします。

## 原因

JavaDocの `@return` の説明に「or equal to」が欠けていたためです。

実装は `return this.compareTo(other) <= 0;` で、等しい場合も `true` を返します。これはメソッド名どおりの動作であり、誤っていたのは説明文だけです。

## 対応方針

`BatchStatus` の `isLessThanOrEqualTo` に付いているJavaDocの `@return` を、実際の判定に合わせて1行修正しています。

```diff
-	 * @return {@code true} if this is less than {@code other}.
+	 * @return {@code true} if this is less than or equal to {@code other}.
```

**対応PRの番号の違い**: 修正内容は同じですが、issueのコメントとdiffで対応PRの番号が異なります。issueのコメントでは [#5286](https://github.com/spring-projects/spring-batch/issues/5286) で解決したとされている一方、今回解析したdiffの参照元は [#5423](https://github.com/spring-projects/spring-batch/pull/5423) です。両者の関係は、issueとdiffの情報からは確認できません。

## バグの発生タイミング

- **バグの発生したSpring Batchのバージョン**: issueに記載がなく、不明
- **バグが発生したコミット**: issueとdiffに情報がなく、不明（リンクなし）

参考として、修正のマイルストーンは6.1.0-M2です。6.0.xへのバックポート対象を示すラベル（`for: backport-to-6.0.x`）も付いていますが、実際に反映されたかどうかは確認できていません。
