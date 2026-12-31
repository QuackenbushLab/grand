from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, re_path
from django.conf import settings
from django.conf.urls import include

from rest_framework import permissions
from drf_yasg.views import get_schema_view
from drf_yasg import openapi

from grandapp import views,api_views

schema_view = get_schema_view(
   openapi.Info(
      title="GRAND API",
      default_version='v1',
      description="GRAND is a database of gene regulatory networks that integrates tissues, cancer, cells, and small molecules. It hosts webserver functionalities to perform cloud analytics on the networks.",
      terms_of_service="https://creativecommons.org/licenses/by-sa/4.0/",
      contact=openapi.Contact(email="https://grand.networkmedicine.org/about/"),
      license=openapi.License(name="GPL License"),
   ),
   public=True,
   permission_classes=(permissions.AllowAny,),
)

#please keep order
urlpatterns = [
    re_path(r'^admin/', admin.site.urls),
    re_path(r'^$', views.home, name='home'),
    re_path(r'^aviator_api/' ,views.aviator_api, name='aviator_api'),
    re_path(r'^about/' ,views.about, name='about'),
    re_path('cell/$' ,views.cell, name='cell'),
    re_path(r'^cell/(\w+)/', view=views.celllanding, name='celllanding'),
    re_path(r'genes/' ,views.genes, name='genes'),
    # The page of one gene and the page of one regulator, and where a visitor looks one up.
    re_path(r'^gene/$', view=views.profileSearch, name='profiles'),
    re_path(r'^gene/(?P<typed>[^/]+)/?$', view=views.geneProfile, name='gene-profile'),
    re_path(r'^tf/$', view=views.profileSearch, name='profiles-tf'),
    re_path(r'^tf/(?P<typed>[^/]+)/?$', view=views.tfProfile, name='tf-profile'),
    re_path(r'pathways/' ,views.pathways, name='pathways'),
    re_path(r'gwascatalog/' ,views.gwascatalog, name='gwascatalog'),
    re_path('cancers/$', view=views.cancer, name='cancers'),
    re_path(r'^cancers/(\w+)/', view=views.cancerlanding, name='cancerlanding'),
    re_path('tissues/$', view=views.tissue, name='tissues'),
    re_path(r'^tissues/phenotypes\.csv$', view=views.tissue_phenotypes_csv, name='tissue_phenotypes_all'),
    re_path(r'^tissues/(\w+)/phenotypes\.csv$', view=views.tissue_phenotypes_csv, name='tissue_phenotypes'),
    re_path(r'^tissues/(\w+)/', view=views.tissuelanding, name='tissuelanding'),
    # Django >= 4 matches a pattern ending in '$' against the whole path, so anchor it
    # (drug names may contain '/', ',' and other characters).
    re_path(r'^drugs/.+_drug/$', view=views.druglanding, name='druglanding'),
    re_path(r'^thanks/', views.thanks, name='thanks'),
    re_path(r'^cclemap/', views.babelomic, name='babelomic'),
    re_path(r'^upload/', views.upload, name='upload'),
    re_path(r'^ownnet/(\d+)/', views.ownnet, name='ownnet'),
    re_path(r'^netcomp/aggregate/(\w+)/', views.netcomp, name='netcomp'),
    re_path(r'^ownnetar/(\d+)/', views.owntaragg, name='owntaragg'),
    re_path(r'networks/aggregate/(\w+)/', view=views.networksagg, name='networksagg'),
    re_path(r'netcomp/targeting/(\w+)/', view=views.difftaragg, name='difftaragg'),
    re_path(r'networks/targeting/(\w+)/', view=views.taragg, name='taragg'),
    re_path(r'networks/drugtarg/(\w+)/', view=views.drugtarg, name='drugtarg'),
    re_path(r'networks/cluesbmit/(\w+)/', view=views.cluesubmit, name='cluesubmit'),
    re_path('drugs/$', view=views.drug, name='drugs'),
    re_path('api/v1/drugapi/', api_views.DruglandingList.as_view()),
    re_path('api/v1/tissueapi/', api_views.TissuelandingList.as_view()),
    re_path('api/v1/cancerapi/', api_views.CancerlandingList.as_view()),
    re_path('api/v1/geneapi/', api_views.GenelandingList.as_view()),
    re_path('api/v1/pathwayapi/', api_views.GobplandingList.as_view()),
    re_path('api/v1/gwasapi/', api_views.GwaslandingList.as_view()),
    # The two analysis tools; with or without the last '/', so that a POST is never redirected.
    re_path(r'^api/v1/cluereg/?$', api_views.ClueregAPI.as_view(), name='api-cluereg'),
    re_path(r'^api/v1/tfenrichment/?$', api_views.TfEnrichmentAPI.as_view(), name='api-tfenrichment'),
    # The tables of phenotypic variables of the pages.
    re_path(r'^api/v1/phenotypes/$', api_views.PhenotypeTablesAPI.as_view(), name='api-phenotype-tables'),
    re_path(r'^api/v1/phenotypes/(?P<table>[\w-]+)/$', api_views.PhenotypesAPI.as_view(), name='api-phenotypes'),
    # All networks by sex, age, tissue, cancer and more: the search page, and the same as an endpoint.
    re_path(r'^api/v1/networks/$', api_views.NetworksAPI.as_view(), name='api-networks'),
    re_path(r'^search/$', view=views.search, name='search'),
    # The script of the help page that makes a compound's targeting profile from one's own networks.
    re_path(r'^cluereg/signature\.py$', view=views.clueregSignature, name='cluereg-signature'),
    # The targeting profile of one compound of CLUEreg: what a query is compared with.
    re_path(r'^cluereg/compound/$', view=views.compoundSearch, name='compound-search'),
    re_path(r'^cluereg/compound/(?P<typed>[^/]+)/profile\.csv$', view=views.compoundProfileFile, name='compound-profile-file'),
    re_path(r'^cluereg/compound/(?P<typed>[^/]+)/?$', view=views.compoundProfile, name='compound-profile'),
    # What the Validate button of the two forms asks: how the names of a list are read.
    re_path(r'^names/check/?$', view=views.checkNames, name='check-names'),
    re_path(r'^cluereg/$', view=views.analysis, name='analysis'),
    # CLUEreg's address until December 2026: links to it and bookmarks keep working.
    re_path(r'^analysis/', view=views.analysisMoved, name='analysis-moved'),
    re_path('disease/',view=views.disease, name='disease'),
    re_path('help/',view=views.help, name='help'),
    re_path('download/',view=views.download, name='download'),
    re_path(r'^priors/$', view=views.priorslist, name='priors'),
    re_path('downloads/',view=views.downloads, name='downloads'),
    re_path(r'^drugresult/(\d+)/reverse/', view=views.drugresult, name='drugresult'),
    re_path(r'^drugresult/(\d+)/similar/', view=views.drugresultsimilar, name='drugresultsimilar'),
    re_path(r'^diseaseresult/(\d+)/gwas/', view=views.diseasegwas, name='diseasegwas'),
    re_path(r'^diseaseresult/(\d+)/hpo/', view=views.diseasehpo, name='diseasehpo'),
    re_path(r'^diseaseresult/(\d+)/tissueex/', view=views.diseasetissueex, name='diseaseex'),
    re_path(r'^diseaseresult/(\d+)/tissuetar/', view=views.diseasetissuetar, name='diseasetar'),
    re_path(r'^swagger/$', schema_view.with_ui('swagger', cache_timeout=0), name='schema-swagger-ui'),
    re_path(r'^redoc/$', schema_view.with_ui('redoc', cache_timeout=0), name='schema-redoc'),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
