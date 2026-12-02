#!/usr/bin/env python3
"""Google Docs API v1 で新規ドキュメントを作成し、本文の先頭にテキストを挿入するスクリプト。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# このスコープを変更した場合は、既存の token.json を削除して再認証してください。
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

SCRIPT_DIR = Path(__file__).resolve().parent
CREDENTIALS_PATH = SCRIPT_DIR / "credentials.json"
TOKEN_PATH = SCRIPT_DIR / "token.json"


def authenticate() -> Credentials:
    """OAuth 2.0 で認証し、有効な認証情報を返す。

    credentials.json / token.json の中身は標準出力・ログに出力しない。
    """
    if not CREDENTIALS_PATH.is_file():
        raise FileNotFoundError(
            "credentials.json が見つかりません。"
            " Google Cloud で作成したデスクトップアプリ用 OAuth クライアントの JSON を "
            f"{CREDENTIALS_PATH} に配置してください。"
        )

    creds: Credentials | None = None

    if TOKEN_PATH.is_file():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as exc:  # noqa: BLE001 - 原因を日本語で伝えるため
                raise RuntimeError(
                    "アクセストークンの更新に失敗しました。"
                    " token.json を削除してから再実行し、"
                    "ブラウザで再認証してください。"
                    f" 詳細: {exc}"
                ) from exc
        else:
            try:
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(CREDENTIALS_PATH), SCOPES
                )
                creds = flow.run_local_server(port=0)
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(
                    "Google アカウントの認証に失敗しました。"
                    " credentials.json が正しいか、"
                    "ブラウザでのログイン・許可が完了したかを確認してください。"
                    f" 詳細: {exc}"
                ) from exc

        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    return creds


def create_document(service, title: str) -> dict:
    """documents.create で指定タイトルの新規ドキュメントを作成し、結果を返す。"""
    return service.documents().create(body={"title": title}).execute()


def insert_text_at_start(service, document_id: str, text: str) -> dict:
    """documents.batchUpdate の insertText で本文の先頭（index=1）にテキストを挿入する。"""
    body = {
        "requests": [
            {
                "insertText": {
                    "location": {"index": 1},
                    "text": text,
                }
            }
        ]
    }
    return (
        service.documents()
        .batchUpdate(documentId=document_id, body=body)
        .execute()
    )


def document_url(document_id: str) -> str:
    """ブラウザで開ける Google ドキュメントの URL を返す。"""
    return f"https://docs.google.com/document/d/{document_id}/edit"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Google Docs API で新規ドキュメントを作成し、本文の先頭にテキストを挿入します。"
    )
    parser.add_argument("title", help="作成するドキュメントのタイトル")
    parser.add_argument("text", help="本文の先頭に挿入するテキスト")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    title: str = args.title
    text: str = args.text

    if not title.strip():
        print("エラー: タイトルが空です。タイトルを指定してください。", file=sys.stderr)
        return 1

    # 1) 認証
    try:
        creds = authenticate()
    except FileNotFoundError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"エラー: 認証処理中に予期しない問題が発生しました。詳細: {exc}", file=sys.stderr)
        return 1

    # 2) ドキュメント作成（documents.create）
    try:
        service = build("docs", "v1", credentials=creds)
        created = create_document(service, title)
    except HttpError as exc:
        print(
            "エラー: Google ドキュメントの作成に失敗しました。"
            f" ステータス: {exc.resp.status} / 詳細: {exc}",
            file=sys.stderr,
        )
        return 1
    except Exception as exc:  # noqa: BLE001
        print(
            f"エラー: ドキュメント作成中に予期しない問題が発生しました。詳細: {exc}",
            file=sys.stderr,
        )
        return 1

    # 3) documentId の取得
    document_id = created.get("documentId")
    if not document_id:
        print(
            "エラー: ドキュメントは作成されましたが、documentId を取得できませんでした。",
            file=sys.stderr,
        )
        return 1

    url = document_url(document_id)

    # 4) 本文の挿入（documents.batchUpdate / insertText、index=1）
    #    ここだけ失敗しても作成済みドキュメントは残るため、URL を必ず表示する。
    try:
        insert_text_at_start(service, document_id, text)
    except HttpError as exc:
        print(
            "エラー: ドキュメントは作成されましたが、本文の挿入に失敗しました。"
            " 作成済みのドキュメントは下記 URL から開けます。"
            " Docs API が有効か、認証アカウントに権限があるかを確認してください。"
            f" ステータス: {exc.resp.status} / 詳細: {exc}",
            file=sys.stderr,
        )
        print(f"タイトル: {title}", file=sys.stderr)
        print(f"ドキュメントID: {document_id}", file=sys.stderr)
        print(f"URL: {url}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(
            "エラー: ドキュメントは作成されましたが、本文の挿入に失敗しました。"
            " 作成済みのドキュメントは下記 URL から開けます。"
            f" 詳細: {exc}",
            file=sys.stderr,
        )
        print(f"タイトル: {title}", file=sys.stderr)
        print(f"ドキュメントID: {document_id}", file=sys.stderr)
        print(f"URL: {url}", file=sys.stderr)
        return 1

    # 5) 成功時の表示
    print("ドキュメントの作成と本文の挿入に成功しました。")
    print(f"タイトル: {title}")
    print(f"ドキュメントID: {document_id}")
    print(f"URL: {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
