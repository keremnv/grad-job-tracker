"""Requires the disposable PostgreSQL 17 qualification environment; fixture HTTP only."""
from datetime import datetime, timezone
import json

import psycopg

from support import DatabaseTest, actor
from jobwatch.discovery.employer_seeds import candidate_from_row
from jobwatch.postgres.employer_registration import register_candidate, review_registration
from jobwatch.postgres.source_registration import route_registration, workday_leads, stage_verified_board
from jobwatch.postgres.auto_activation import activate_validated_candidates, stage_auto_candidates, validate_staged_candidates
from jobwatch.postgres.publisher import Collector
from jobwatch.postgres.collection import fetch
from test_discovery_m0_m1_pg import sitemap, page

AT = datetime(2026,12,1,tzinfo=timezone.utc)
BASE = 'https://acme.wd3.myworkdayjobs.com/Graduate'
ACTOR = 'fixture:m6b'


class SourceRegistrationTests(DatabaseTest):
    def register(self, provider, url, name='Test', website='https://example.org'):
        obj = candidate_from_row('stapply_postings', {
            'company':name,'company_website':website,'country_iso':'GB',
            'title':'Graduate Software Engineer','ats_type':provider,'url':url,
        },source_uri='https://example.net/dataset',snapshot_sha256='a'*64,
            row_locator=url,observed_at=AT)
        with self.target.connect('jobwatch_collector') as conn:
            return register_candidate(conn,obj,actor=ACTOR)[0]

    def verify_fixture(self, key):
        with self.target.connect('jobwatch_collector') as conn:
            conn.execute("""UPDATE jobwatch.discovered_boards SET identity_status='verified_official_link',
                 identity_checked_at=now(),identity_evidence='Fixture independent site link',
                 official_website='https://example.org',careers_url='https://example.org/careers',
                 probe_status='active_uk_relevant',priority_vacancies=1,uk_vacancies=1,total_vacancies=1
                 WHERE board_key=%s""",(key,))

    def test_route_and_replay_not_activation_and_region_conflict(self):
        url = BASE+'/job/London/Role_123-1'
        rid = self.register('workday',url)
        other = self.register('lever','https://jobs.lever.co/test/abc')
        conflict = self.register('lever','https://jobs.eu.lever.co/test/def')
        with self.target.connect('jobwatch_collector') as conn:
            self.assertEqual(route_registration(conn,rid), {'status':'routed','board_key':'workday:acme.wd3.graduate'})
            self.assertEqual(route_registration(conn,rid)['status'],'reused')
            self.assertEqual(workday_leads(conn,'acme.wd3.Graduate'),[{'registration_id':rid,'url':url}])
            self.assertEqual(route_registration(conn,other)['status'],'routed')
            self.assertEqual(route_registration(conn,conflict)['status'],'conflicting_scope')
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.sources'),1)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.employer_registration_board_links'),2)
        self.rejected(psycopg.errors.InsufficientPrivilege,
                      'DELETE FROM jobwatch.employer_registration_board_links',user='jobwatch_collector')

    def test_dataset_spelling_routes_to_the_monitored_workday_source(self):
        # Real dataset rows lower-case the career site; the monitored source keeps its verified spelling.
        with self.target.connect('jobwatch_owner') as conn, conn.transaction():
            actor(conn)
            sid=conn.execute("""INSERT INTO jobwatch.sources(provider,board,region,employer_id,status)
                VALUES ('workday','acme.wd3.Graduate','global',%s,'candidate') RETURNING id""",(self.employer,)).fetchone()['id']
        url=BASE.replace('Graduate','graduate')+'/job/London/Role_123-1'
        rid=self.register('workday',url)
        other=self.register('workday','https://acme.wd3.myworkdayjobs.com/Interns/job/London/Role_1-1')
        clash=self.register('workday','https://acme.wd3.myworkdayjobs.com/interns/job/London/Role_2-1')
        with self.target.connect('jobwatch_collector') as conn:
            self.assertEqual(route_registration(conn,rid),{'status':'routed','board_key':'workday:acme.wd3.graduate'})
            self.assertEqual(workday_leads(conn,'acme.wd3.Graduate'),[{'registration_id':rid,'url':url}])
            # Without a source neither spelling is established, so a second one is still deferred.
            self.assertEqual(route_registration(conn,other)['status'],'routed')
            self.assertEqual(route_registration(conn,clash)['status'],'conflicting_scope')
        self.assertEqual(self.scalar("SELECT board FROM jobwatch.discovered_boards WHERE source_id=%s",(sid,)),'acme.wd3.Graduate')
        self.assertEqual(self.scalar("SELECT board FROM jobwatch.sources WHERE id=%s",(sid,)),'acme.wd3.Graduate')

    def test_reviewed_employer_without_website_cannot_use_name_alone(self):
        rid=self.register('ashby','https://jobs.ashbyhq.com/acme/abc',website='')
        with self.target.connect('jobwatch_collector') as conn:
            route_registration(conn,rid)
        self.verify_fixture('ashby:acme')
        with self.target.connect('jobwatch_owner') as conn:
            result=stage_auto_candidates(conn)
            self.assertIn('employer_collision_without_domain_proof', result['deferred'][0]['reasons'])
            review_registration(conn,rid,employer_id=self.employer,status='accepted',reason='fixture',
                                actor=ACTOR,expected_review_id=None)
            with self.assertRaisesRegex(ValueError,'website_unresolved'):
                stage_verified_board(conn,'ashby:acme',employer_id=self.employer,actor=ACTOR)
            with conn.transaction():
                actor(conn)
                conn.execute("UPDATE jobwatch.employers SET careers_url='https://example.org/careers' WHERE id=%s",(self.employer,))
            sid=stage_verified_board(conn,'ashby:acme',employer_id=self.employer,actor=ACTOR)
            self.assertEqual(stage_verified_board(conn,'ashby:acme',employer_id=self.employer,actor=ACTOR),sid)
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.sources WHERE id=%s',(sid,)),'candidate')

    def test_review_changed_after_staging_blocks_automatic_activation(self):
        rid=self.register('greenhouse','https://job-boards.greenhouse.io/acme/jobs/1')
        with self.target.connect('jobwatch_collector') as conn:
            route_registration(conn,rid)
        self.verify_fixture('greenhouse:acme')
        with self.target.connect('jobwatch_owner') as conn:
            review=lambda status,employer,expected: review_registration(conn,rid,employer_id=employer,status=status,
                reason='fixture',actor=ACTOR,expected_review_id=expected)
            last=review('accepted',self.employer,None)
            self.assertEqual(len(stage_auto_candidates(conn,dry_run=False)['staged']),1)
            job={'id':1,'internal_job_id':1,'title':'Graduate Engineer','content':'x','location':{'name':'London'},
                 'absolute_url':'https://job-boards.greenhouse.io/acme/jobs/1'}
            collector=Collector(self.target.config('jobwatch_collector'),actor=ACTOR)
            checked=validate_staged_candidates(collector,get_json=lambda _:{'jobs':[job],'meta':{'total':1}},pause=lambda _:None,fixture=True)
            self.assertEqual(len(checked['validated']),1)
            with conn.transaction():
                actor(conn)
                other=conn.execute("INSERT INTO jobwatch.employers(slug,name) VALUES ('other','Other') RETURNING id").fetchone()['id']
            activate=lambda: activate_validated_candidates(conn,dry_run=False,fixture=True)
            for status,employer,reason in (('disputed',None,'conflicting_registration_reviews'),
                                           ('rejected',None,'registration_review_rejected'),
                                           ('accepted',other,'conflicting_registration_reviews')):
                last=review(status,employer,last)
                self.assertEqual(activate()['deferral_reasons'],{reason:1})
            review('accepted',self.employer,last)
            self.assertEqual(len(activate()['activated']),1)

    def test_workday_frozen_lead_and_positive_publication(self):
        first = BASE+'/job/London/Role_123-1'
        second = BASE+'/job/London/Role_124-1'
        rid=self.register('workday',first)
        with self.target.connect('jobwatch_collector') as conn:
            route_registration(conn,rid)
        self.verify_fixture('workday:acme.wd3.graduate')
        with self.target.connect('jobwatch_owner') as conn:
            review_registration(conn,rid,employer_id=self.employer,status='accepted',reason='fixture',
                                actor=ACTOR,expected_review_id=None)
            sid=stage_verified_board(conn,'workday:acme.wd3.graduate',employer_id=self.employer,actor=ACTOR)
            with conn.transaction():
                actor(conn)
                conn.execute("UPDATE jobwatch.sources SET status='monitored',endpoint_checked_at=now() WHERE id=%s",(sid,))
        collector=Collector(self.target.config('jobwatch_collector'),actor=ACTOR)
        r=collector.register(sid)
        later=self.register('workday',second)
        with self.target.connect('jobwatch_collector') as conn:
            route_registration(conn,later)
        self.assertEqual(collector.register(sid,run_id=r.id).metadata,r.metadata)
        self.assertEqual(r.metadata['source']['workday_leads'],[{'registration_id':rid,'url':first}])
        pages={BASE+'/siteMap.xml':sitemap(),first:page('Graduate Software Engineer','123')}
        observation=fetch(r,get_text=lambda url,**_:pages[url],pause=lambda _:None)
        self.assertFalse(observation.absence_safe)
        self.assertEqual(collector.publish(observation),'published')
        raw=json.loads(bytes(self.scalar('SELECT evidence FROM jobwatch.posting_versions')))
        self.assertEqual(raw['registration_id'],rid)
        self.assertEqual(self.scalar('SELECT count(*) FROM jobwatch.postings'),1)

    def test_smartrecruiters_collect_publish_no_absence(self):
        rid=self.register('smartrecruiters','https://jobs.smartrecruiters.com/Acme/123-x')
        with self.target.connect('jobwatch_collector') as conn:
            route_registration(conn,rid)
        self.verify_fixture('smartrecruiters:acme')
        with self.target.connect('jobwatch_owner') as conn:
            review_registration(conn,rid,employer_id=self.employer,status='accepted',reason='fixture',
                                actor=ACTOR,expected_review_id=None)
            sid=stage_verified_board(conn,'smartrecruiters:acme',employer_id=self.employer,actor=ACTOR)
            with conn.transaction():
                actor(conn)
                conn.execute("UPDATE jobwatch.sources SET status='monitored',endpoint_checked_at=now() WHERE id=%s",(sid,))
        collector=Collector(self.target.config('jobwatch_collector'),actor=ACTOR)
        item={'id':'123','company':{'identifier':'Acme'},'name':'Graduate Engineer'}
        details={**item,'applyUrl':'https://jobs.smartrecruiters.com/Acme/123-x',
                 'location':{'city':'London','country':'GB'},'jobAd':{'sections':{'jobDescription':{'text':'Build things'}}}}
        def read(url):
            return {'limit':50,'offset':0,'totalFound':1,'content':[item]} if '?' in url else details
        r=collector.register(sid)
        ob=fetch(r,get_json=read,pause=lambda _:None)
        self.assertFalse(ob.absence_safe)
        self.assertEqual(collector.publish(ob),'published')
        r2=collector.register(sid)
        ob2=fetch(r2,get_json=lambda _: {'limit':50,'offset':0,'totalFound':0,'content':[]},pause=lambda _:None)
        self.assertEqual(collector.publish(ob2),'published')
        self.assertEqual(self.scalar('SELECT status FROM jobwatch.postings'),'listed')

    def test_successfactors_check_activate_collect_and_no_daily_noise(self):
        from jobwatch.postgres.endpoints import activate_source, check_endpoint
        insert = """INSERT INTO jobwatch.sources(provider,board,region,employer_id,status,validation_url,
            mapping_verified_at,mapping_verified_by,mapping_evidence)
            VALUES ('successfactors',%s,%s,%s,'candidate','https://careers.example.com/',now(),'fixture','Fixture own domain') RETURNING id"""
        with self.target.connect('jobwatch_owner') as conn:
            for board, region in (('career5','global'), ('Careers.example.com','global'), ('127.0.0.1','global'), ('careers.example.com','eu')):
                with self.assertRaises(psycopg.errors.CheckViolation), conn.transaction():
                    actor(conn)
                    conn.execute(insert,(board,region,self.employer))
            with conn.transaction():
                actor(conn)
                sid=conn.execute(insert,('careers.example.com','global',self.employer)).fetchone()['id']
        def feed(expires, text, numbers=(21,)):
            items=''.join(f"""<item><title>Graduate Developer (Leeds, GB)</title><description>{text}</description>
                <link>https://careers.example.com/job/Leeds-Graduate/{n}/</link><g:id>{n}</g:id>
                <g:expiration_date>{expires}</g:expiration_date><g:location>Leeds, GB</g:location></item>""" for n in numbers)
            xml='<rss xmlns:g="http://base.google.com/ns/1.0"><channel>'+items+'</channel></rss>'
            return lambda url, **_: xml
        collector=Collector(self.target.config('jobwatch_collector'),actor=ACTOR)
        check=check_endpoint(collector,sid,get_text=feed('2027-01-31','Python'))
        self.assertEqual(check['status'],'validated')
        with self.target.connect('jobwatch_owner') as conn:
            activate_source(conn,sid,check['run_id'],actor=ACTOR)
        def publish(read):
            observed=fetch(collector.register(sid),get_text=read)
            self.assertFalse(observed.absence_safe)
            self.assertEqual(collector.publish(observed),'published')
        versions='SELECT count(*) FROM jobwatch.posting_versions'
        publish(feed('2027-01-31','Python',(21,22)))
        self.assertEqual(self.scalar(versions),2)
        publish(feed('2027-02-01','Python',(21,22)))  # only the automatic expiry date moved
        self.assertEqual(self.scalar(versions),2)
        publish(feed('2027-02-02','Python and SQL'))  # one advert changed, the other is missing
        self.assertEqual(self.scalar(versions),3)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.postings WHERE status='listed'"),2)
