#!/usr/bin/env python3
"""Explicit database setup for Roamwell."""

from app import init_db

def init_database():
    """Create missing tables and seed required local service accounts."""
    init_db()
    print("Roamwell database initialization completed.")

if __name__ == '__main__':
    init_database()
