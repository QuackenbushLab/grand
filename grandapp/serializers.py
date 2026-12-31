from rest_framework import serializers

from . import filelabels, priors
from .models import Disease, Cell, Tissue, Tissuelanding, Druglanding, Cancerlanding, Genelanding, Gobp, Gwascata

class Labelled(serializers.ModelSerializer):
        """An entry with its label: what it is about, where its data come from and its tool, in
        the words the pages use for the entry (grandapp/filelabels.py); and with the versions of the
        databases its priors were made from (grandapp/priors.py)."""
        label = serializers.SerializerMethodField(help_text='What the entry is: what it is about, the source of its data and its tool, in that order.')
        precision = serializers.CharField(help_text='Precision the tool was run with: D for double, S for single.')
        ppiVersion = serializers.SerializerMethodField(help_text='Database the PPI prior was made from, and its version; empty for a tool without a PPI prior.')
        motifVersion = serializers.SerializerMethodField(help_text='Database the regulation prior (TF motifs or miRNA targets) was made from, and its version.')
        version = serializers.IntegerField(help_text='Version of the network.')
        versionDate = serializers.DateField(help_text='Day the files of this version were added to GRAND.')

        def get_label(self, entry):
                return filelabels.entryLabel(entry, filelabels.apart(entry))

        def get_ppiVersion(self, entry):
                return priors.name(entry.ppi)

        def get_motifVersion(self, entry):
                return priors.name(entry.motif)

class TissuelandingSerializer(Labelled):
        class Meta:
                model = Tissuelanding
                fields = ('label','tissue','tissueLink','tool','netzoo','netzooLink','netzooRel','network','ppi','ppiLink','ppiVersion','motif','motifVersion','expression','expLink','tfs','genes','refs','refs2','samples','precision','version','versionDate')

        def to_representation(self, instance):
                data = super().to_representation(instance)
                return data

class GenelandingSerializer(serializers.ModelSerializer):
        class Meta:
                model = Genelanding
                fields = ('pr_gene_id','pr_gene_symbol','pr_gene_title','pr_is_lm','pr_is_bing')

        def to_representation(self, instance):
                data = super().to_representation(instance)
                return data

class GobplandingSerializer(serializers.ModelSerializer):
        class Meta:
                model = Gobp
                fields = ('idd','term','goid','genelist')

        def to_representation(self, instance):
                data = super().to_representation(instance)
                return data

class GwaslandingSerializer(serializers.ModelSerializer):
        class Meta:
                model = Gwascata
                fields = ('idd','term','genelist')

        def to_representation(self, instance):
                data = super().to_representation(instance)
                return data

class CancerlandingSerializer(Labelled):
        class Meta:
                model = Cancerlanding
                fields = ('label','cancer','cancerLink','tool','netzoo','netzooLink','netzooRel','network','ppi','ppiLink','ppiVersion','motif','motifVersion','expression','expLink','tfs','genes','refs','refs2','samples','precision','version','versionDate')

        def to_representation(self, instance):
                data = super().to_representation(instance)
                return data

class DruglandingSerializer(Labelled):
        class Meta:
                model  = Druglanding
                fields = ('label','number','drug','tool','netzoo','netzooRel','network','ppi','motif','expression','tfs','genes','ppiLink','ppiVersion','motifVersion','precision','version','versionDate','refs','samples','expLink','nnets','druglink','nsamples','avgtftar','avggenetar','moa','indication')

        def to_representation(self, instance):
                data = super().to_representation(instance)
                #data['is_on_sale'] = instance.is_on_sale()
                #data['current_price'] = instance.current_price()
                return data
