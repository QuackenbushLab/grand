function [netRes, repPres, netTFs, netGenes] = reproduceGrandNetwork(netZoo, netZooVer, netZooTool, ...
    ppiLink, motifLink, expLink, networkLink, sampleLink, firstSample, lastSample, workDir, poolLinks, expScale)
%% Description:
%%               reproduceGrandNetwork computes a network of the GRAND database
%%               (https://grand.networkmedicine.org) again from the inputs GRAND serves, with the
%%               release of netZoo (https://netzoo.github.io) the network was computed with, and
%%               compares the result with the network GRAND serves.
%%               It 1. downloads that release of netZoo from GitHub,
%%                  2. downloads the inputs (public files: no account and no other program is needed),
%%                  3. writes them the way the functions of that release read them,
%%                  4. runs the tool,
%%                  5. downloads the served network and compares.
%%
%% Inputs:
%%               netZoo     : implementation of netZoo, 'netZooM'
%%               netZooVer  : release of netZoo, e.g., '0.1'
%%               netZooTool : 'PANDA', 'PANDA-LIONESS', 'LIONESS', 'PUMA' or 'OTTER'
%%               ppiLink    : address of the TF-TF interaction file; '-' when the network has none
%%               motifLink  : address of the prior regulatory network
%%               expLink    : address of the gene expression (genes by samples)
%%               networkLink: address of the network GRAND serves; '' or a page anchor when the
%%                            entry is a set of sample-specific networks
%%               sampleLink : sample-specific networks: address of the served network of one
%%                            sample, with %s in place of the name of the sample; '' to skip
%%               firstSample, lastSample: sample-specific networks: the samples to compute, by
%%                            their position in the expression file (lastSample = -1: to the last)
%%               workDir    : folder for the downloads and the results (optional)
%%               poolLinks  : sample-specific networks computed in one run together with the
%%                            samples of other expression files (the GTEx tissues): the
%%                            addresses of those files, same genes in the same order (optional)
%%               expScale   : 'log2(x+1)' when the served expression is log2(x + 1) of the table
%%                            the network was computed from (the colon cancer data of GEO): the
%%                            log is taken back before the run (optional)
%%
%% Outputs:
%%               netRes     : the computed network, regulators by genes. For sample-specific
%%                            networks: the network of all samples (those of poolLinks included);
%%                            the network of each sample is written into the folder 'lioness' of
%%                            workDir
%%               repPres    : largest absolute difference with the network GRAND serves; one
%%                            value per computed sample for sample-specific networks; NaN where
%%                            no comparison was made. The served files are rounded (the GTEx
%%                            networks to 5 significant digits, the colon ones to 6 decimals):
%%                            a difference of that size is the rounding. A gene that holds one
%%                            value for all regulators in the served network is left out
%%               netTFs     : names of the rows of netRes
%%               netGenes   : names of the columns of netRes
%%
%% Which releases it knows:
%%               PANDA and LIONESS of netZooM 0.1 (panda_run.m and lioness_run.m are scripts),
%%               PUMA of netZooM 0.3, OTTER of netZooM 0.5.2,
%%               LIONESS of netZooM 0.5.3 (panda_run and lioness_run are functions).
%%
%% Needs:
%%               MATLAB with the Statistics and Machine Learning Toolbox, and a connection to
%%               the internet. A network of 30,000 genes takes about 64 GB of memory and one
%%               PANDA run of that size about an hour. Sample-specific networks take one such
%%               run per sample, after one for all samples: the comparison comes when all the
%%               samples asked for are computed, so try lastSample = firstSample first.
%%
%% Authors:
%%               Marouen Ben Guebila 6/2020; rewritten 12/2026

    if nargin < 8,  sampleLink  = ''; end
    if nargin < 9,  firstSample = 1;  end
    if nargin < 10, lastSample  = -1; end
    if nargin < 11 || isempty(workDir), workDir = fullfile(pwd, 'grand_reproduce'); end
    if nargin < 12, poolLinks = {}; end
    if nargin < 13, expScale = ''; end
    if strcmp(netZooTool, 'PANDA-LIONESS'), netZooTool = 'LIONESS'; end
    recipe = [netZoo ' ' netZooVer ' ' netZooTool];
    known  = {'netZooM 0.1 PANDA', 'netZooM 0.1 LIONESS', 'netZooM 0.3 PUMA', ...
              'netZooM 0.5.2 OTTER', 'netZooM 0.5.3 LIONESS'};
    if ~any(strcmp(recipe, known))
        error('reproduceGrandNetwork:recipe', 'No recipe for %s. Known: %s.', recipe, strjoin(known, '; '));
    end
    if ~isempty(expScale) && ~any(strcmp(recipe, {'netZooM 0.1 PANDA', 'netZooM 0.1 LIONESS'}))
        error('reproduceGrandNetwork:scale', 'expScale is known for PANDA and LIONESS of netZooM 0.1 only.');
    end
    if ~exist(workDir, 'dir'), mkdir(workDir); end
    here = cd(workDir); workDir = pwd; cd(here);     % its full path: the scripts of release 0.1 run from their own folder
    fprintf('%s; files in %s\n', recipe, workDir);

    %% 1. The release of netZoo
    zooDir = fullfile(workDir, [netZoo '-' netZooVer]);
    if ~exist(zooDir, 'dir')
        zipFile = fullfile(workDir, [netZoo '-' netZooVer '.zip']);
        fetchFile(['https://github.com/netZoo/' netZoo '/archive/refs/tags/' netZooVer '.zip'], zipFile);
        unzip(zipFile, workDir);
    end

    %% 2. The inputs
    expFile   = fetchFile(expLink,   fullfile(workDir, ['expression_' linkName(expLink)]));
    motifFile = fetchFile(motifLink, fullfile(workDir, ['motif_' linkName(motifLink)]));
    ppiFile   = '';
    if isAddress(ppiLink)
        ppiFile = fetchFile(ppiLink, fullfile(workDir, ['ppi_' linkName(ppiLink)]));
    end

    %% 3. and 4. Write the inputs as the release reads them, and run the tool
    sampleNets  = {};       % sample-specific networks: one file per computed sample
    sampleNames = {};
    switch recipe
        case {'netZooM 0.1 PANDA', 'netZooM 0.1 LIONESS'}
            % The readers of this release take the expression as text separated by tabs with
            % no header line, and the two priors as three columns without quotation marks.
            [expClean, netGenes, sampleNames] = cleanExpression(expFile, fullfile(workDir, 'expression.txt'));
            if ~isempty(expScale)
                expClean = rescaleExpression(expClean, fullfile(workDir, 'expression_rescaled.txt'), expScale);
            end
            if ~isempty(poolLinks)
                % One run over the samples of several expression files: their columns are put
                % after those of the entry, so that the samples of the entry keep their position
                tables = {expClean};
                for k = 1:numel(poolLinks)
                    tableFile = fetchFile(poolLinks{k}, fullfile(workDir, ['expression_' linkName(poolLinks{k})]));
                    tables{end + 1} = cleanExpression(tableFile, fullfile(workDir, sprintf('expression_%d.txt', k))); %#ok<AGROW>
                end
                expClean = poolExpression(tables, fullfile(workDir, 'expression_all.txt'));
                for k = 2:numel(tables), delete(tables{k}); end
            end
            motifClean = cleanEdges(motifFile, fullfile(workDir, 'motif.txt'));
            ppiClean   = '';
            if ~isempty(ppiFile), ppiClean = cleanEdges(ppiFile, fullfile(workDir, 'ppi.txt')); end
            if strcmp(netZooTool, 'PANDA')
                [netRes, netTFs] = pandaScript01(zooDir, expClean, motifClean, ppiClean, '', '');
            else
                tempDir = fullfile(workDir, 'panda_temp');
                [netRes, netTFs] = pandaScript01(zooDir, expClean, motifClean, ppiClean, tempDir, ...
                    fullfile(tempDir, 'panda.mat'));
                if lastSample == -1, lastSample = numel(sampleNames); end
                lionessDir = fullfile(workDir, 'lioness');
                if ~exist(lionessDir, 'dir'), mkdir(lionessDir); end
                lionessScript01(zooDir, tempDir, lionessDir, firstSample, lastSample);
                for k = firstSample:lastSample
                    sampleNets{end + 1} = fullfile(lionessDir, sprintf('lioness.%d.mat', k)); %#ok<AGROW>
                end
                sampleNames = sampleNames(firstSample:lastSample);
            end

        case 'netZooM 0.3 PUMA'
            % RunPUMA reads its files as PANDA of release 0.1 does. The regulators of these
            % priors are microRNAs: they are listed in the file RunPUMA takes as mir_file.
            [expClean, netGenes] = cleanExpression(expFile, fullfile(workDir, 'expression.txt'));
            motifClean = cleanEdges(motifFile, fullfile(workDir, 'motif.txt'));
            ppiClean   = '';
            if ~isempty(ppiFile), ppiClean = cleanEdges(ppiFile, fullfile(workDir, 'ppi.txt')); end
            fid = fopen(motifClean, 'r'); c = textscan(fid, '%s%*s%*f'); fclose(fid);
            netTFs  = unique(c{1});
            mirFile = fullfile(workDir, 'mir.txt');
            fid = fopen(mirFile, 'w'); fprintf(fid, '%s\n', netTFs{:}); fclose(fid);
            addpath(fullfile(zooDir, 'netZooM', 'tools'));
            addpath(fullfile(zooDir, 'netZooM', 'puma'));
            outTag = fullfile(workDir, 'puma');
            RunPUMA(outTag, 0.1, motifClean, expClean, ppiClean, mirFile);
            % RunPUMA writes regulator, gene, prior and network, one line per pair, gene by gene
            fid = fopen([outTag '_FinalNetwork.pairs'], 'r'); c = textscan(fid, '%*s%*s%*f%f'); fclose(fid);
            netRes = reshape(c{1}, numel(netTFs), numel(netGenes));

        case 'netZooM 0.5.2 OTTER'
            % The three inputs are tables with names. The motif is served genes by TFs: otter
            % takes it TFs by genes. The co-expression is the correlation between the genes.
            [Expr, netGenes] = readMatrix(expFile);
            [Motif, motifGenes, netTFs] = readMatrix(motifFile);
            [PPI, ppiRows, ppiCols] = readMatrix(ppiFile);
            [ok, at] = ismember(netGenes, motifGenes);
            if ~all(ok), error('reproduceGrandNetwork:names', '%d genes of the expression are not in the motif.', sum(~ok)); end
            Motif = Motif(at, :)';
            [ok1, r] = ismember(netTFs, ppiRows); [ok2, c] = ismember(netTFs, ppiCols);
            if ~all(ok1) || ~all(ok2), error('reproduceGrandNetwork:names', 'TFs of the motif are not in the PPI.'); end
            PPI = PPI(r, c);
            addpath(fullfile(zooDir, 'netZooM', 'otter'));
            netRes = otter(Motif, PPI, corrcoef(Expr'));

        case 'netZooM 0.5.3 LIONESS'
            % panda_run and lioness_run of this release read the served files as they are.
            % The settings are those the cell line networks were computed with.
            addpath(genpath(fullfile(zooDir, 'netZooM')));
            tempDir = fullfile(workDir, 'panda_temp');
            if ~exist(tempDir, 'dir'), mkdir(tempDir); end
            pandaFile = fullfile(tempDir, 'panda.mat');
            [netRes, netTFs, netGenes] = panda_run('', expFile, motifFile, ppiFile, pandaFile, tempDir, ...
                0.1, 0, 'intersection', 0.5, 0, 'Tfunction', 'cpu', 'double', 0);
            X = load(fullfile(tempDir, 'expression.transposed.mat'));
            sampleNames = X.ExpTbl.Properties.RowNames; clear X
            if lastSample == -1, lastSample = numel(sampleNames); end
            lionessDir = fullfile(workDir, 'lioness');
            if ~exist(lionessDir, 'dir'), mkdir(lionessDir); end
            lioness_run(fullfile(tempDir, 'expression.transposed.mat'), fullfile(tempDir, 'motif.normalized.mat'), ...
                fullfile(tempDir, 'ppi.normalized.mat'), pandaFile, lionessDir, firstSample, lastSample, ...
                0.1, 2, '', 'cpu', 0, 0, 1, 'double', 1, 1);
            sampleNames = sampleNames(firstSample:lastSample);
            for k = 1:numel(sampleNames)
                sampleNets{end + 1} = fullfile(lionessDir, [sampleNames{k} '.csv']); %#ok<AGROW>
            end
    end
    netTFs = netTFs(:); netGenes = netGenes(:);
    save(fullfile(workDir, 'reproduced.mat'), 'netRes', 'netTFs', 'netGenes', '-v7');

    %% 5. Compare with what GRAND serves
    if isempty(sampleNets)
        repPres = NaN;
        if isAddress(networkLink)
            served  = fetchFile(networkLink, fullfile(workDir, ['network_' linkName(networkLink)]));
            repPres = compareNetworks(netRes, netTFs, netGenes, served);
        end
    else
        repPres = nan(1, numel(sampleNets));
        for k = 1:numel(sampleNets)
            if isempty(sampleLink), continue; end
            [~, ~, ext] = fileparts(sampleNets{k});
            if strcmp(ext, '.mat')
                X = load(sampleNets{k}); sampleNet = X.PredNet; sampleTFs = netTFs; sampleGenes = netGenes;
            else
                [sampleNet, sampleTFs, sampleGenes] = readMatrix(sampleNets{k});
            end
            address = sprintf(sampleLink, sampleNames{k});
            try
                served = fetchFile(address, fullfile(workDir, ['network_' linkName(address)]));
            catch problem
                fprintf('Sample %s: no served network could be downloaded from %s (%s)\n', ...
                    sampleNames{k}, address, problem.message);
                continue
            end
            fprintf('Sample %s: ', sampleNames{k});
            repPres(k) = compareNetworks(sampleNet, sampleTFs, sampleGenes, served);
        end
    end
end

function yes = isAddress(link)
    yes = ischar(link) && numel(link) > 7 && strncmp(link, 'http', 4);
end

function name = linkName(link)
    % the name of the file an address ends with
    cut  = find(link == '/', 1, 'last');
    name = link(cut + 1:end);
end

function file = fetchFile(link, file)
    % downloads link into file, unless the file is already there
    if exist(file, 'file'), return; end
    fprintf('Downloading %s\n', link);
    part = [file '.part'];
    if exist('OCTAVE_VERSION', 'builtin')
        urlwrite(link, part);              % GNU Octave has no websave
    else
        websave(part, link, weboptions('Timeout', Inf));
    end
    movefile(part, file);
end

function [outFile, genes, samples] = cleanExpression(inFile, outFile)
    % Writes an expression table as text separated by tabs, without quotation marks and
    % without header line. The numbers are copied as they are written, not converted.
    tab = sprintf('\t'); nl = sprintf('\n');
    txt = fileread(inFile);
    txt = strrep(strrep(txt, '"', ''), sprintf('\r'), '');
    stop  = find(txt == nl, 1);
    first = txt(1:stop - 1);
    if ~any(first == tab) && any(first == ',')
        txt = strrep(txt, ',', tab); first = strrep(first, ',', tab);
    end
    cells = strsplit(first, tab, 'CollapseDelimiters', false);
    if isnan(str2double(cells{2})) && ~any(strcmpi(cells{2}, {'NA', 'NaN'}))
        samples = cells(2:end);            % a header line: the names of the samples
        txt = txt(stop + 1:end);
    else
        samples = cell(1, numel(cells) - 1);
        for k = 1:numel(samples), samples{k} = sprintf('sample%d', k); end
    end
    genes = regexp(txt, '^[^\t\n]+', 'match', 'lineanchors');
    fid = fopen(outFile, 'w'); fwrite(fid, txt); fclose(fid);
    fprintf('Expression: %d genes, %d samples\n', numel(genes), numel(samples));
end

function outFile = rescaleExpression(inFile, outFile, expScale)
    % Writes an expression table written by cleanExpression on the scale its network was
    % computed on. 'log2(x+1)': the table is log2(x + 1) of that scale, so 2.^table - 1 is written.
    if ~strcmp(expScale, 'log2(x+1)')
        error('reproduceGrandNetwork:scale', 'Unknown expScale %s. Known: log2(x+1).', expScale);
    end
    tab = sprintf('\t');
    fid = fopen(inFile, 'r'); first = fgetl(fid); frewind(fid);
    n = sum(first == tab);
    c = textscan(fid, ['%s' repmat('%f', 1, n)], 'Delimiter', tab);
    fclose(fid);
    X = 2 .^ cat(2, c{2:end}) - 1;
    form = ['%s' repmat('\t%.17g', 1, n) '\n'];
    fid = fopen(outFile, 'w');
    for k = 1:size(X, 1), fprintf(fid, form, c{1}{k}, X(k, :)); end
    fclose(fid);
    fprintf('The served expression is log2(x + 1) of the table of the run: 2.^x - 1 written for the run.\n');
end

function outFile = poolExpression(tables, outFile)
    % Puts the columns of expression tables written by cleanExpression side by side, line by
    % line. The tables must list the same genes in the same order.
    tab = sprintf('\t'); nl = sprintf('\n');
    fids = zeros(1, numel(tables));
    for k = 1:numel(tables), fids(k) = fopen(tables{k}, 'r'); end
    out = fopen(outFile, 'w');
    nGenes = 0; nSamples = 0; problem = '';
    line = fgetl(fids(1));
    while ischar(line) && isempty(problem)
        cut = find(line == tab, 1);
        fwrite(out, line);
        if nGenes == 0, nSamples = sum(line == tab); end
        for k = 2:numel(fids)
            row = fgetl(fids(k));
            if ~ischar(row) || ~strncmp(row, line, cut)
                problem = sprintf('The expression files do not list the same genes in the same order (line %d of %s).', ...
                    nGenes + 1, tables{k});
                break
            end
            fwrite(out, row(cut:end));
            if nGenes == 0, nSamples = nSamples + sum(row == tab); end
        end
        fwrite(out, nl);
        nGenes = nGenes + 1;
        line = fgetl(fids(1));
    end
    for k = 2:numel(fids)
        if isempty(problem) && ischar(fgetl(fids(k)))
            problem = sprintf('%s lists more genes than the expression file of the entry.', tables{k});
        end
    end
    for k = 1:numel(fids), fclose(fids(k)); end
    fclose(out);
    if ~isempty(problem), error('reproduceGrandNetwork:genes', '%s', problem); end
    fprintf('Expression of the %d files together: %d genes, %d samples\n', numel(tables), nGenes, nSamples);
end

function outFile = cleanEdges(inFile, outFile)
    % A prior written with quotation marks around its names is written again without them
    fid = fopen(inFile, 'r'); head = fread(fid, 10000, '*char')'; fclose(fid);
    if any(head == '"')
        txt = strrep(fileread(inFile), '"', '');
        fid = fopen(outFile, 'w'); fwrite(fid, txt); fclose(fid);
    else
        outFile = inFile;
    end
end

function [M, rowNames, colNames] = readMatrix(file)
    % Reads a table of numbers with a header line of column names and a first column of row
    % names, separated by commas or tabs, with or without quotation marks
    tab = sprintf('\t'); nl = sprintf('\n');
    txt = fileread(file);
    txt = strrep(strrep(txt, '"', ''), sprintf('\r'), '');
    stop  = find(txt == nl, 1);
    first = txt(1:stop - 1);
    delim = ','; if any(first == tab), delim = tab; end
    colNames = strsplit(first, delim, 'CollapseDelimiters', false);
    colNames = colNames(2:end);
    c = textscan(txt(stop + 1:end), ['%s' repmat('%f', 1, numel(colNames))], 'Delimiter', delim);
    rowNames = c{1};
    M = [c{2:end}];
    colNames = colNames(:);
end

function repPres = compareNetworks(net, tfs, genes, servedFile)
    % Largest absolute difference between a computed network and the served one, entry by
    % entry after the names of the two are matched
    [served, servedTFs, servedGenes] = readMatrix(servedFile);
    [okT, atT] = ismember(servedTFs, tfs);
    [okG, atG] = ismember(servedGenes, genes);
    if ~all(okT) || ~all(okG) || numel(tfs) ~= numel(servedTFs) || numel(genes) ~= numel(servedGenes)
        fprintf('served: %d by %d, computed: %d by %d, in both: %d by %d. ', numel(servedTFs), ...
            numel(servedGenes), numel(tfs), numel(genes), sum(okT), sum(okG));
    end
    served = served(okT, okG);
    net    = net(atT(okT), atG(okG));
    one = size(served, 1) > 1 & max(served, [], 1) == min(served, [], 1);
    if any(one)
        fprintf('%d genes hold one value for all regulators in the served network and are left out. ', sum(one));
        served = served(:, ~one); net = net(:, ~one);
    end
    d = abs(served(:) - net(:));
    repPres = max(d);
    c = corrcoef(served(:), net(:));
    fprintf('largest absolute difference with the network of GRAND %g (median %g, correlation %.8f)\n', ...
        repPres, median(d), c(1, 2));
end

function [AgNet, TFNames] = pandaScript01(zooDir, exp_file, motif_file, ppi_file, save_temp, panda_out) %#ok<INUSD,STOUT>
    % panda_run.m of netZooM 0.1 is a script: it reads its settings from the workspace and
    % leaves the network in AgNet (regulators in the order of TFNames, genes in the order of
    % the expression file)
    alpha    = 0.1; %#ok<NASGU>
    lib_path = fullfile(zooDir, 'netzoo-m', 'lib'); %#ok<NASGU>
    run(fullfile(zooDir, 'netzoo-m', 'panda_run.m'));
end

function lionessScript01(zooDir, tempDir, save_dir, START, END) %#ok<INUSD>
    % lioness_run.m of netZooM 0.1 is a script as well. It reads what panda_run.m saved and
    % writes one file per sample, lioness.<position of the sample>.mat, holding PredNet
    exp_file   = fullfile(tempDir, 'expression.transposed.mat'); %#ok<NASGU>
    motif_file = fullfile(tempDir, 'motif.normalized.mat'); %#ok<NASGU>
    ppi_file   = fullfile(tempDir, 'ppi.normalized.mat'); %#ok<NASGU>
    panda_file = fullfile(tempDir, 'panda.mat'); %#ok<NASGU>
    alpha      = 0.1; %#ok<NASGU>
    ascii_out  = 0; %#ok<NASGU>
    lib_path   = fullfile(zooDir, 'netzoo-m', 'lib'); %#ok<NASGU>
    run(fullfile(zooDir, 'netzoo-m', 'lioness_run.m'));
end
