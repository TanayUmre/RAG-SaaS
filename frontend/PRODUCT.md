# Folio

<!-- impeccable:product-schema 1 -->

## Platform

Responsive web application.

## Stack

React, Vite, and Tailwind CSS. The existing FastAPI backend provides the API.

## Users and purpose

People working through uploaded PDFs need to find a passage, ask a question, and check where an answer came from. The primary task after sign-in is asking questions with citations. Managing PDFs supports it.

## Workflows

Create an account or sign in, upload a text PDF, ask a question, and see the answer with source filenames and page numbers. Users can list and delete their own PDFs and retry indexing when a document is pending. During a model outage, the API can return matching excerpts.

## Constraints

The existing API defines authentication, quotas, ownership, and indexing. The frontend displays page references and leaves original PDF storage to the user's own files. Credentials stay on the server. No existing frontend, brand assets, or administrative routes were found in the workspace.
