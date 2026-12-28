from rest_framework import serializers

from . import filelabels
from .models import Disease, Cell, Tissue, Tissuelanding, Druglanding, Cancerlanding, Genelanding, Gobp, Gwascata

class Labelled(serializers.ModelSerializer):
        """An entry with its label: what it is about, where its data come from and its tool, in
        the words the pages use for the entry (grandapp/filelabels.py)."""
        label = serializers.SerializerMethodField(help_text='What the entry is: what it is about, the source of its data and its tool, in that order.')

        def get_label(self, entry):
                return filelabels.entryLabel(entry, filelabels.apart(entry))

class TissuelandingSerializer(Labelled):
        class Meta:
                model = Tissuelanding
                fields = ('label','tissue','tissueLink','tool','netzoo','netzooLink','netzooRel','network','ppi','ppiLink','motif','expression','expLink','tfs','genes','refs','refs2','samples')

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
                fields = ('label','cancer','cancerLink','tool','netzoo','netzooLink','netzooRel','network','ppi','ppiLink','motif','expression','expLink','tfs','genes','refs','refs2','samples')

        def to_representation(self, instance):
                data = super().to_representation(instance)
                return data

class DruglandingSerializer(Labelled):
        class Meta:
                model  = Druglanding
                fields = ('label','number','drug','tool','netzoo','netzooRel','network','ppi','motif','expression','tfs','genes','ppiLink','refs','samples','expLink','nnets','druglink','nsamples','avgtftar','avggenetar','moa','indication')

        def to_representation(self, instance):
                data = super().to_representation(instance)
                #data['is_on_sale'] = instance.is_on_sale()
                #data['current_price'] = instance.current_price()
                return data
