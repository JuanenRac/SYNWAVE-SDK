<!-- =============================================================================
SYNWAVE-SDK
Copyright (C) JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
GPL-3.0-or-later - see LICENSE
============================================================================= -->

<p align="center">
  <img src="images/SYNWAVE_BANNER.svg" alt="SYNWAVE-SDK banner" width="100%">
</p>

# SYNWAVE-SDK

<p align="center">
  <a href="README.md">English</a> |
  <a href="README_spa.md">Español</a> |
  <a href="README_deu.md">Deutsch</a> |
  <a href="README_fra.md">Français</a> |
  <a href="README_ita.md">Italiano</a> |
  <b>日本語</b> |
  <a href="README_zho.md">简体中文</a> |
  <a href="README_por.md">Português</a>
</p>

**SYNWAVE の公開 API を使うプログラム向けのクライアントライブラリです。**

<p align="center">
  <img src="https://img.shields.io/badge/License-GPL%203.0--or--later-D90429.svg" alt="GPL-3.0-or-later">
  <img src="https://img.shields.io/badge/Language-Python-5E656E.svg" alt="Language: Python">
  <img src="https://img.shields.io/badge/Version-0.0.6-D90429.svg" alt="Version: 0.0.6">
  <img src="https://img.shields.io/badge/Maturity-scaffolding-0B0B0D.svg" alt="Maturity: scaffolding">
</p>

---

**現状の正直な説明:** このリポジトリは初期段階です。実装されているのは以下に挙げる内容だけで、SYNWAVE の実機で動かしたものもありません。

---

## 📋 概要

| | |
|---|---|
| バージョン | `0.0.6` |
| 成熟度 | 初期段階 |
| 技術構成 | Python 3.11+, TypeScript |
| 対象 | サードパーティーのプログラム |
| ライセンス | GPL-3.0-or-later |
| テスト | 183 (`unittest`, `node --test`) |

## 📡 これは何か

SYNWAVE の公開 API を使うプログラム向けのクライアントライブラリです。

SYNWAVE は、外部増幅器向けの小信号 RF 出力を持つデジタル FM（87-108 MHz）と DAB（174-230 MHz）の送信機・励振器のプロジェクトです。数値は設計目標であり、実測値ではありません。

## 🧩 アーキテクチャ

<p align="center">
  <img src="images/architecture.svg" alt="アーキテクチャ" width="100%">
</p>

SYNWAVE-SERVER が公開するものだけを、SYNWAVE-CORE の契約に沿って利用します。まずは Python と TypeScript です。

## 🔧 現時点の内容

トークン付きの Python と TypeScript のクライアントです。ヘルス、情報、自分の身元、測定値、アラームとイベントの取得に加え、設定トランザクション、イベントを失わずに再接続するイベント WebSocket のフォロワー、RF の消音、アラームの確認応答、故障の解除の命令を送れます。サーバーの拒否はコード付きのエラーとして届きます。送信を有効化・開始する呼び出しはありません。テスト付きです。両クライアントはミュート要求の状態（要求中、確認済み、未確認、不明）も読み取れます。サインイン、ユーザー、ワンタイムコード、バックアップ、プログラム更新（二段階の確認）、サーバーパネルにも対応します。どちらも FM と DAB のスナップショットと測定量のカタログの取得、測定値の履歴の照会とエクスポート、設定の読み取り・変更・取り消し、セッションの一覧と終了、ノードの取得・登録・削除、サーバー経由の RF アナライザーの読み取り（レベルは相対値で未校正）、通知チャネルの取得とテスト通知の登録もできます。サーバーの測定値はシミュレーションであり、そのように表示されます。また、RDS テキストのデータソースと出力レベルのタイムテーブル（シミュレーションのみ）も扱えます。サーバーの DAB+ ストリーミング局とそのマルチプレックス（実際の音声を扱うソフトウェアで、RF は出しません）も扱え、ライセンス上限を超えるレベルが拒否された場合はその上限を返します（[STATIONS.md](docs/STATIONS.md)、英語）。

両クライアントは、単一の番組編成表の読み取りと設定、装置プロファイルの読み取りと工場操作としての固定、RDS2 搬送波の計画の設定、緊急警報の発出と終了もできます。いずれもシミュレーションで、これらの経路を持つ SYNWAVE-SERVER が必要です。

## 📸 スクリーンショット

表示されているコマンドの実際の出力を `tools/screenshots.py`（ワークフロー `Screenshots`）が画像にしたものです。値はすべてシミュレーションであり、ハードウェアの測定値ではありません。

<p align="center">
  <img src="docs/screenshots/health-and-state.png" alt="シミュレートサーバーに対するヘルスと状態のサンプル" width="90%">
  <br>
  <sub>シミュレートサーバーに対するヘルスと状態のサンプル</sub>
</p>

<p align="center">
  <img src="docs/screenshots/follow-events.png" alt="模擬障害を発生させながらのイベント追跡" width="90%">
  <br>
  <sub>模擬障害を発生させながらのイベント追跡</sub>
</p>

## 📊 プロジェクトの状況

| 項目 | 状態 |
|---|---|
| 構成、テスト、CI | 🟡 |
| 機能 | 🟡 |
| 実機での検証 | 🔴 |

🟡 着手済み、💡 予定、🔴 未実施。

## 📂 リポジトリ構成

```text
SYNWAVE-SDK/
├── .github/
│       # ワークフローとテンプレート
├── docs/
│       # ドキュメントと図の元データ
├── examples/
│       # サンプル
├── images/
│       # バナー、アイコン、図
├── python/
│       # Python のクライアント・解析
├── tests/
│       # テスト
├── tools/
│       # ツールと検証スクリプト
├── typescript/
│       # TypeScript クライアント
├── README.md, README_deu.md, README_fra.md, README_ita.md
│   README_jpn.md, README_por.md, README_spa.md, README_zho.md
│       # この文書の 8 言語版
├── CODE_OF_CONDUCT.md, CONTRIBUTING.md, SECURITY.md
│   SUPPORT.md
│       # 貢献、行動規範、セキュリティ、サポート
├── .gitattributes, .gitignore
│       # Git の設定
├── pyproject.toml
│       # ビルド設定
├── build-test.bat, build-test.sh, build.bat, build.sh
│   test.bat, test.sh
│       # ビルド・テスト・実行用スクリプト
├── CHANGELOG.md
│       # 変更履歴
├── LICENSE
│       # ライセンス本文
└── synwave.project.json
        # プロジェクトマニフェスト
```

<p align="center">
  <img src="images/repository-structure.svg" alt="リポジトリ構成" width="100%">
</p>

## 🚀 はじめに

リポジトリを検査してから、ビルドとテストを行います。ビルドは GitHub Actions でも実行されます。

```bash
python tools/synwave_ci_validate.py
npm --prefix typescript ci
npm --prefix typescript run typecheck
python -m unittest discover -s tests -v
npm --prefix typescript test
```

## 🛡️ 安全

既定では何も送信しません。アームは設定とは別の操作で、独立したハードウェアの RF 禁止が最終決定権を持ちます。古い値や欠けた値は不明であり、正常とは扱いません。多くの国で送信には免許が必要です。

## 🔗 関連リポジトリ

**SYNWAVE** は独立したリポジトリで構成されています。それぞれに固有のバージョン、テスト、README があります。全体は次のとおりです。

* **[SYNWAVE-CORE](https://github.com/JuanenRac/SYNWAVE-CORE)** - SYNWAVE の共通モデル。他のリポジトリが土台にする契約と定義です。
* **[SYNWAVE-DOCS](https://github.com/JuanenRac/SYNWAVE-DOCS)** - SYNWAVE の公開ドキュメントと、ブランド画像と全リポジトリの README を生成するツールです。
* **[SYNWAVE-SERVER](https://github.com/JuanenRac/SYNWAVE-SERVER)** - SYNWAVE のサーバー。API、状態、オーケストレーションについてクライアントが接続する唯一の窓口です。
* **[SYNWAVE-STUDIO](https://github.com/JuanenRac/SYNWAVE-STUDIO)** - コンピューターから SYNWAVE を設定・操作する Web アプリケーションです。
* **[SYNWAVE-HMI](https://github.com/JuanenRac/SYNWAVE-HMI)** - ESP32-P4 タッチディスプレイ上の、装置のローカル操作卓です。
* **[SYNWAVE-ANDROID](https://github.com/JuanenRac/SYNWAVE-ANDROID)** - スマートフォンやタブレットから SYNWAVE を監視・操作する Android アプリです。
* **[SYNWAVE-IOS](https://github.com/JuanenRac/SYNWAVE-IOS)** - SYNWAVE を監視・操作する iPhone アプリです。Android 版を移植したものです。
* **[SYNWAVE-WATCH-ANDROID](https://github.com/JuanenRac/SYNWAVE-WATCH-ANDROID)** - 手首でアラートと簡単な状態を確認する Wear OS アプリです。
* **[SYNWAVE-MEDIA](https://github.com/JuanenRac/SYNWAVE-MEDIA)** - メディアの取り込み。符号化の前段となる入力、バッファ、リサンプリング、メタデータを担当します。
* **[SYNWAVE-ENCODER](https://github.com/JuanenRac/SYNWAVE-ENCODER)** - プロジェクトで独自開発する SYNWAVE の符号化エンジンです。
* **[SYNWAVE-MUX](https://github.com/JuanenRac/SYNWAVE-MUX)** - 放送方式ごとの多重化を担当します。対象は FM と DAB です。
* **[SYNWAVE-BROADCAST](https://github.com/JuanenRac/SYNWAVE-BROADCAST)** - 放送サービスの編成と調整。プロファイル、継続性、切り替えを扱います。
* **[SYNWAVE-CONTROL](https://github.com/JuanenRac/SYNWAVE-CONTROL)** - サービスとハードウェアの境界。抽象化、ドライバー、監視を担当します。
* **[SYNWAVE-FPGA](https://github.com/JuanenRac/SYNWAVE-FPGA)** - FPGA 設計。信号経路のリアルタイム部分とハードウェア保護を担当します。
* **[SYNWAVE-RF](https://github.com/JuanenRac/SYNWAVE-RF)** - RF 制御。プロファイル、送信許可、校正データ、テレメトリを扱います。
* **[SYNWAVE-RF-ANALYZER](https://github.com/JuanenRac/SYNWAVE-RF-ANALYZER)** - 出力信号から結合して取り出したサンプルの取得と測定を担当します。
* **[SYNWAVE-HARDWARE](https://github.com/JuanenRac/SYNWAVE-HARDWARE)** - キャリア基板の設計ファイル。変換器、クロック、小信号 RF、インターロックを含みます。
* **[SYNWAVE-PA](https://github.com/JuanenRac/SYNWAVE-PA)** - FM と DAB を分けた電力増幅段と、そのフィルター・冷却の設計です。
* **[SYNWAVE-POWER](https://github.com/JuanenRac/SYNWAVE-POWER)** - 電源、直流配電、保護、電源投入順序の設計です。
* **[SYNWAVE-FIRMWARE](https://github.com/JuanenRac/SYNWAVE-FIRMWARE)** - モジュール内のコントローラー用ファームウェアです。増幅段、電源、補助監視を対象とします。
* **[SYNWAVE-OS](https://github.com/JuanenRac/SYNWAVE-OS)** - 演算モジュール用の Linux イメージ。サービス、更新、復旧を含みます。
* **[SYNWAVE-INFRA](https://github.com/JuanenRac/SYNWAVE-INFRA)** - 配布まわり。パッケージ化、署名、構成部品一覧、展開、切り戻しを担当します。
* **[SYNWAVE-TOOLS](https://github.com/JuanenRac/SYNWAVE-TOOLS)** - 開発ツール。検証、診断、ログ解析、実験室向けの補助を提供します。
* **[SYNWAVE-TEST](https://github.com/JuanenRac/SYNWAVE-TEST)** - エコシステム全体向けのシミュレーター、適合性テストベクトル、試験ベンチです。
* **SYNWAVE-SDK** (このリポジトリ) - SYNWAVE の公開 API を使うプログラム向けのクライアントライブラリです。
* **[SYNWAVE-UPDATER](https://github.com/JuanenRac/SYNWAVE-UPDATER)** - コンピューター上の SYNWAVE リポジトリを、コマンドラインまたは 8 言語のウィンドウから、1 プロジェクトずつ検出・インストール・更新します。

## 👤 作者

**JuanenRac (Electro Hobby 3D)** · electrohobby3d@gmail.com

## 📄 ライセンス

詳細は [LICENSE](LICENSE) (GPL-3.0-or-later).
