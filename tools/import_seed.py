"""Explicit import entry point. Never publishes content or overwrites a version."""
import argparse
import json
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.app.settings import ROOT, Settings
from apps.api.app.storage.seed import load_bundle, import_bundle, read, SeedConflict
from apps.api.app.study.editions import import_course


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--path',type=Path,default=ROOT/'content/seed')
    parser.add_argument('--dry-run',action='store_true')
    args=parser.parse_args()
    try:
        bundle=load_bundle(args.path)
        if args.dry_run:
            print(json.dumps({'status':'validated','content_versions':len(bundle.records),
                'spans':len(bundle.spans),'materials':len(bundle.materials),'writes':False}))
            return 0
        settings=Settings()
        if not settings.database_url:raise SeedConflict('DATABASE_NOT_CONFIGURED')
        engine=create_engine(settings.database_url.get_secret_value(),echo=False,hide_parameters=True)
        try:
            with Session(engine) as session,session.begin():
                result=import_bundle(session,bundle,read(ROOT/'content/reviews/T004-owner-acceptance.json'))
                if args.path.resolve() == (ROOT/'content/seed').resolve():
                    result['course_edition'] = import_course(session)
                    from apps.api.app.study.expansion import expansion
                    result['expanded_edition'] = expansion(session)
            print(json.dumps({'status':'imported',**result},ensure_ascii=False))
        finally:engine.dispose()
        return 0
    except Exception as exc:
        # Do not echo SQL parameters, connection URLs, private JSON or raw provider errors.
        code=str(exc).split(':')[0] if isinstance(exc,SeedConflict) else type(exc).__name__
        print(json.dumps({'status':'failed','code':code,'transaction':'rolled_back_or_not_started'}))
        return 1


if __name__=='__main__':raise SystemExit(main())
